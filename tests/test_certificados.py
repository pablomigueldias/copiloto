"""PDF novo na pasta de certificados entra sozinho no perfil."""
from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from app.candidatura import certificados as c
from app.db.models.pessoal.perfil_mestre import PerfilMestre
from app.db.session import get_session
from app.llm import gateway
from app.llm.tipos import LLMIndisponivel, RespostaCrua


class Leitor:
    """Finge o Claude lendo o PDF: a resposta depende do nome do arquivo."""

    nome = "falso"

    def __init__(self, respostas: dict[str, dict | Exception]) -> None:
        self.respostas, self.lidos = respostas, []

    async def gerar(self, prompt, *, modelo, json_mode=False, temperatura=None, opcoes=None):
        nome = opcoes["arquivo"].rsplit("/", 1)[-1]
        self.lidos.append(nome)
        r = self.respostas[nome]
        if isinstance(r, Exception):
            raise r
        return RespostaCrua(texto=json.dumps(r, ensure_ascii=False), modelo=modelo)

    async def embedar(self, textos, *, modelo):
        return [[0.0] * 1024 for _ in textos]


@pytest.fixture
def pasta(tmp_path, monkeypatch):
    (tmp_path / "data" / "certificados").mkdir(parents=True)
    monkeypatch.setattr(c, "BASE_DIR", tmp_path)
    monkeypatch.setattr(c, "PASTA", tmp_path / "data" / "certificados")
    monkeypatch.setattr(c, "PERFIL", tmp_path / "data" / "perfil_mestre.json")
    monkeypatch.setattr(c, "PULADOS", tmp_path / "data" / "pulados.json")
    c.PERFIL.write_text(json.dumps({"nome": "Pablo Miguel Dias Ortiz", "certificacoes": [
        {"nome": "SQL 2016", "tema": "Banco de dados", "instituicao": "Impacta",
         "prova": "data/certificados/sql.pdf"},
        {"nome": "Prompting Responsável: Maximizar a IA no seu negócio",
         "instituicao": "Santander Open Academy", "prova": "data/certificados/prompt.pdf"},
    ]}))
    for nome in ("sql.pdf", "prompt.pdf"):
        (c.PASTA / nome).write_bytes(b"%PDF")
    yield tmp_path
    gateway.usar_provider(gateway.OllamaProvider())


def _usar(respostas):
    leitor = Leitor(respostas)
    gateway.usar_provider(leitor)
    return leitor


def _perfil():
    return json.loads(c.PERFIL.read_text())["certificacoes"]


async def test_pdf_novo_entra_no_arquivo_e_no_banco(pasta):
    async with get_session() as s:
        s.add(PerfilMestre(nome="Pablo", ativo=True, certificacoes=[]))
        await s.commit()
    (c.PASTA / "novo.pdf").write_bytes(b"%PDF")
    (c.PASTA / "novo.pdf:Zone.Identifier").write_text("lixo do Windows")
    leitor = _usar({"novo.pdf": {
        "pessoa": "Pablo Ortiz", "curso": "Introdução à Engenharia de Prompts",
        "instituicao": "DIO", "ano": 2026, "carga": "1h", "tema": "IA",
    }})

    assert await c.cadastrar_novos() == ["Introdução à Engenharia de Prompts"]
    assert leitor.lidos == ["novo.pdf"]
    assert _perfil()[-1] == {
        "nome": "Introdução à Engenharia de Prompts", "tema": "IA", "instituicao": "DIO",
        "ano": 2026, "carga": "1h", "prova": "data/certificados/novo.pdf",
    }
    async with get_session() as s:
        banco = (await s.scalars(select(PerfilMestre).where(PerfilMestre.ativo))).first()
    assert banco.certificacoes[-1]["nome"] == "Introdução à Engenharia de Prompts"
    # Da segunda vez não há o que ler.
    assert await c.cadastrar_novos() == [] and leitor.lidos == ["novo.pdf"]


async def test_de_outra_pessoa_repetido_ou_ilegivel_nao_entra(pasta):
    for nome in ("outro.pdf", "copia.pdf", "nada.pdf", "fora.pdf"):
        (c.PASTA / nome).write_bytes(b"%PDF")
    antes = _perfil()
    leitor = _usar({
        "outro.pdf": {"pessoa": "Maria Souza", "curso": "Python"},
        "copia.pdf": {"pessoa": "PABLO MIGUEL DIAS ORTIZ",
                      "curso": "Prompting Responsável: Maximize a IA no seu negócio",
                      "instituicao": "Santander"},
        "nada.pdf": {"pessoa": "", "curso": ""},
        "fora.pdf": LLMIndisponivel("limite"),
    })

    assert await c.cadastrar_novos() == []
    assert _perfil() == antes
    pulados = json.loads(c.PULADOS.read_text())
    assert set(pulados) == {"outro.pdf", "copia.pdf", "nada.pdf"}
    assert "Maria Souza" in pulados["outro.pdf"]["motivo"]
    # O pulado não é lido de novo; o que falhou por o Claude estar fora, é.
    leitor.lidos.clear()
    await c.cadastrar_novos()
    assert leitor.lidos == ["fora.pdf"]


def test_nome_do_certificado():
    assert c.e_meu("Pablo Ortiz", "Pablo Miguel Dias Ortiz")
    assert not c.e_meu("Pablo Souza", "Pablo Miguel Dias Ortiz")
    assert not c.e_meu("Maria Ortiz", "Pablo Miguel Dias Ortiz")


def test_mesmo_curso_emitido_duas_vezes():
    a = {"nome": "HTML5 Fundamentos", "instituicao": "Impacta"}
    assert c.mesmo_curso(a, {"nome": "HTML5 Fundamentos (online)", "instituicao": "Impacta"})
    assert c.mesmo_curso(a, {"nome": "HTML5 Fundamentos (online) - 40 horas", "instituicao": "Impacta"})
    assert not c.mesmo_curso(a, {"nome": "HTML5 Avançado", "instituicao": "Impacta"})
    assert not c.mesmo_curso(a, {"nome": "HTML5 Fundamentos", "instituicao": "Alura"})
