"""O desvio para os modelos gratuitos, e a volta ao Claude quando eles falham."""
from __future__ import annotations

import json

import httpx
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.db.models.ai_call import AiCall
from app.core.db.session import get_session
from app.core.llm import gateway
from app.core.llm.providers.livre import LivreProvider
from app.core.llm.tipos import LLMIndisponivel, RespostaCrua

SCHEMA = {"type": "object", "required": ["ok"], "properties": {"ok": {"type": "boolean"}}}


class Claude:
    nome = "claude"

    def __init__(self):
        self.chamadas = 0

    async def gerar(self, prompt, *, modelo, json_mode=False, temperatura=None, opcoes=None):
        self.chamadas += 1
        return RespostaCrua(texto='{"ok": true}', modelo=modelo)


def resposta(texto="pronto", fim="stop"):
    return httpx.Response(
        200,
        json={"choices": [{"message": {"content": texto}, "finish_reason": fim}], "usage": {}},
        headers={"x-routed-via": "groq/llama"},
    )


@pytest.fixture
def montar(monkeypatch):
    """`montar(resposta)` → (claude, pedidos que chegaram ao gratuito)."""
    gateway.resetar_breakers()
    gateway.usar_provider(None)
    monkeypatch.setattr(settings, "livre_chave", "chave-de-teste")
    monkeypatch.setattr(settings, "livre_agentes", "candidatura,blog")
    monkeypatch.setattr(settings, "livre_modelo", "auto")  # não o do .env da máquina

    def _montar(resp):
        claude, pedidos = Claude(), []

        def atender(req):
            pedidos.append(req)
            if isinstance(resp, Exception):
                raise resp
            return resp

        monkeypatch.setitem(gateway._providers, "claude", claude)
        monkeypatch.setitem(
            gateway._providers, "livre", LivreProvider(httpx.MockTransport(atender))
        )
        return claude, pedidos

    yield _montar
    gateway.resetar_breakers()


async def test_curriculo_vai_para_o_gratuito_e_registra_quem_escreveu(montar):
    claude, pedidos = montar(resposta())
    r = await gateway.gerar("x", tarefa="redigir", agente="candidatura.curriculo.topo")
    assert (r.texto, r.modelo, claude.chamadas) == ("pronto", "groq/llama", 0)
    assert pedidos[0].headers["authorization"] == "Bearer chave-de-teste"
    assert json.loads(pedidos[0].content)["model"] == "auto"
    async with get_session() as s:
        linha = (await s.execute(select(AiCall).order_by(AiCall.id.desc()).limit(1))).scalar_one()
    assert (linha.provider, linha.modelo, linha.sucesso) == ("livre", "groq/llama", True)


@pytest.mark.parametrize("agente", ["conhecimento.transcricao.nota", "copiloto.api"])
async def test_nota_e_pergunta_continuam_so_no_claude(montar, agente):
    claude, pedidos = montar(resposta())
    await gateway.gerar("x", tarefa="redigir", agente=agente)
    assert (claude.chamadas, pedidos) == (1, [])


@pytest.mark.parametrize("agente", ["comercial.pesquisador", "redator_comercial"])
async def test_dado_de_cliente_nao_vai_nem_para_o_gratuito(montar, monkeypatch, agente):
    monkeypatch.setattr(settings, "livre_agentes", "candidatura,comercial,redator_comercial")
    claude, pedidos = montar(resposta())
    with pytest.raises(LLMIndisponivel):
        await gateway.gerar("x", tarefa="redigir", agente=agente)
    assert (claude.chamadas, pedidos) == (0, [])


@pytest.mark.parametrize(
    "resp",
    [
        httpx.Response(503, json={"error": {"code": "no_providers_configured"}}),
        httpx.Response(502, text="<html>"),
        httpx.Response(200, json={"choices": []}),
        httpx.ConnectError("fora do ar"),
        resposta("pela met", fim="length"),
        resposta("   "),
    ],
)
async def test_gratuito_falhou_o_claude_assume(montar, resp):
    claude, _ = montar(resp)
    r = await gateway.gerar("x", tarefa="redigir", agente="blog.rascunho")
    assert claude.chamadas == 1 and r.modelo == settings.claude_modelo


async def test_json_ruim_tenta_duas_vezes_e_passa_ao_claude(montar):
    claude, pedidos = montar(resposta("não sei"))
    r = await gateway.gerar(
        "x", tarefa="extrair", agente="candidatura.extrator", json_schema=SCHEMA
    )
    assert (r.json, len(pedidos), claude.chamadas) == ({"ok": True}, 2, 1)


async def test_sem_chave_nada_muda(montar, monkeypatch):
    monkeypatch.setattr(settings, "livre_chave", "")
    claude, pedidos = montar(resposta())
    await gateway.gerar("x", tarefa="redigir", agente="blog.rascunho")
    assert (claude.chamadas, pedidos) == (1, [])


def test_por_padrao_curriculo_fica_no_claude_e_blog_vai_ao_gratuito(monkeypatch):
    from app.core.config import Settings

    monkeypatch.setattr(settings, "livre_chave", "x")
    monkeypatch.setattr(settings, "livre_agentes", Settings.model_fields["livre_agentes"].default)
    assert gateway.usa_livre("blog.geracao")
    assert not gateway.usa_livre("candidatura.curriculo.bullets")
