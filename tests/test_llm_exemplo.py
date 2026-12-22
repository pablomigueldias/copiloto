"""O provider de respostas prontas: o modo demo não chama modelo nenhum."""
from __future__ import annotations

import json

import pytest

from app.core.config import settings
from app.core.llm import gateway
from app.core.llm.providers.exemplo import PASTA
from app.core.llm.tipos import LLMIndisponivel
from app.dominios.blog import geracao
from app.dominios.blog.modelos import BlogPost
from app.dominios.candidatura import extrator, salario


@pytest.fixture(autouse=True)
def exemplo(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "exemplo")
    monkeypatch.setattr(settings, "livre_chave", "x")  # nem o gratuito entra
    yield
    gateway.resetar_breakers()


async def _gerar(prompt: str, agente: str, **kw):
    return await gateway.gerar(prompt, tarefa="extrair", agente=agente, **kw)


async def test_a_marca_escolhe_a_resposta():
    a = await _gerar("vaga na Aurora Exemplo", "candidatura.extrator", json_schema=extrator.SCHEMA)
    b = await _gerar("vaga na Boreal Exemplo", "candidatura.extrator", json_schema=extrator.SCHEMA)
    assert "FastAPI" in a.json["stack"] and "Airflow" in b.json["stack"]


async def test_sem_resposta_pronta_avisa_e_nao_derruba_as_outras():
    for _ in range(settings.llm_breaker_falhas + 1):
        with pytest.raises(LLMIndisponivel, match="modo demo|Circuito"):
            await _gerar("vaga que alguém colou", "candidatura.extrator")
    assert (await _gerar("qualquer", "candidatura.match")).texto


async def test_o_comercial_continua_bloqueado():
    with pytest.raises(LLMIndisponivel, match="CLAUDE_BLOQUEADO"):
        await _gerar("ficha", "comercial.pesquisador")


async def test_salario_traz_as_fontes_que_cita():
    r = await _gerar("cargo", salario.AGENTE, json_schema=salario.SCHEMA, web=True)
    assert len(salario.fontes_validas(r.json["fontes"], r.links)) >= salario.MIN_FONTES


async def test_o_blog_gera_um_rascunho_que_passa_na_regua():
    assert (await geracao.situacao())["disponivel"] is True
    descricao, corpo = geracao._ler_saida((await _gerar("pauta", "blog.rascunho")).texto)
    post = BlogPost(titulo="x", pilar="dados-ml", tags=["python", "postgres"],
                    origem=[{"vault": "nota.md"}])
    assert geracao._problemas(post, corpo, descricao) == []


def test_todo_json_de_exemplo_abre():
    arquivos = list(PASTA.glob("*.json"))
    assert arquivos
    for a in arquivos:
        json.loads(a.read_text(encoding="utf-8"))
