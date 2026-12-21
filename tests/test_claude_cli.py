"""O Claude pela CLI: roteamento, leitura da resposta e falha."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.llm import gateway
from app.llm.providers.claude_cli import ClaudeCliProvider, _ambiente
from app.llm.tipos import LLMIndisponivel


@pytest.fixture(autouse=True)
def _limpar():
    # Sobra de outro arquivo: com provider forçado, o bloqueio nem é consultado.
    gateway.usar_provider(None)
    gateway.resetar_breakers()
    yield
    gateway.resetar_breakers()


def test_le_resposta_e_recusa_erro():
    bom = {"subtype": "success", "is_error": False, "result": "oi", "usage": {"input_tokens": 3}}
    assert ClaudeCliProvider._ler(json.dumps(bom), "", "sonnet").texto == "oi"
    for ruim in (json.dumps({**bom, "is_error": True, "result": "limite atingido"}), "nada"):
        with pytest.raises(LLMIndisponivel):
            ClaudeCliProvider._ler(ruim, "", "sonnet")


def test_chave_de_api_nao_vaza_para_a_cli(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("CLAUDECODE", "1")
    assert not {"ANTHROPIC_API_KEY", "CLAUDECODE"} & set(_ambiente())


async def test_claude_fora_levanta_erro_em_vez_de_calar():
    """Sem LLM local não há segundo destino: quem chama precisa saber."""
    with pytest.raises(LLMIndisponivel):
        await gateway.gerar("x", tarefa="redigir", agente="conhecimento.transcricao.bloco1")


async def test_ollama_nao_gera_texto():
    with pytest.raises(LLMIndisponivel):
        await gateway.OllamaProvider().gerar("x", modelo="qualquer")


@pytest.mark.parametrize("modulo", ["pesquisador", "redator"])
async def test_comercial_nunca_chega_ao_claude(monkeypatch, modulo):
    """Os nomes vêm dos módulos: renomear um agente não pode abrir a porta."""
    import importlib

    chamadas = []

    class Espiao:
        nome = "claude"

        async def gerar(self, prompt, **_):
            chamadas.append(prompt)

    monkeypatch.setitem(gateway._providers, "claude", Espiao())
    agente = importlib.import_module(f"app.comercial.crm.{modulo}").AGENTE
    with pytest.raises(LLMIndisponivel, match="CLAUDE_BLOQUEADO"):
        await gateway.gerar("dados do cliente", tarefa="extrair", agente=agente)
    assert chamadas == []


async def test_arquivo_vai_numa_pasta_vazia_e_so_ele_pode_ser_lido(monkeypatch, tmp_path):
    from app.llm.providers import claude_cli

    pdf = tmp_path / "Meu Certificado.PDF"
    pdf.write_bytes(b"%PDF")
    visto = {}

    class Processo:
        returncode = 0

        async def communicate(self, entrada):
            visto["entrada"] = entrada.decode()
            visto["arquivos"] = sorted(p.name for p in Path(visto["cwd"]).iterdir())
            bom = {"subtype": "success", "is_error": False, "result": "{}"}
            return json.dumps(bom).encode(), b""

    async def abrir(*args, cwd, **_):
        visto["args"], visto["cwd"] = args, cwd
        return Processo()

    monkeypatch.setattr(claude_cli, "_programa", lambda: "claude")
    monkeypatch.setattr(claude_cli.asyncio, "create_subprocess_exec", abrir)
    await ClaudeCliProvider().gerar("leia", modelo="haiku", opcoes={"arquivo": str(pdf)})

    args = visto["args"]
    assert args[args.index("--tools") + 1] == "Read"
    assert args[args.index("--allowedTools") + 1] == "Read(./documento.pdf)"
    assert visto["arquivos"] == ["documento.pdf"]
    assert "./documento.pdf" in visto["entrada"]
    assert not Path(visto["cwd"]).exists()   # a cópia some depois
