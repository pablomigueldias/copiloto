"""`exemplos/` é público: dado com cara de real não entra, nem por engano.

A regra é a marca, não o palpite: todo contato segue um formato que nenhuma
pessoa tem. O que foge da marca reprova, mesmo que também seja inventado.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
# Documentação oficial citada como fonte num post. Site inventado usa `.test`.
SITES_REAIS = {"www.postgresql.org", "pandas.pydata.org"}

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# De 10 a 14 dígitos com pontuação de telefone, CPF ou CNPJ no meio.
_NUMERO = re.compile(r"(?<![\w.-])\+?\(?\d(?:[\s().\-/]{0,2}\d){9,13}(?![\w-])")
_TELEFONE_OK = re.compile(r"\(11\) 90000-00\d\d")
_SITE = re.compile(r"(?:https?://|www\.)([\w.-]+)", re.IGNORECASE)
_REDE = re.compile(r"(?:linkedin|github|instagram|facebook)\.com/\S+|wa\.me/\S+", re.IGNORECASE)


def suspeitos(texto: str) -> list[str]:
    ruins = [e for e in _EMAIL.findall(texto) if not e.lower().endswith("@exemplo.com.br")]
    ruins += [n for n in _NUMERO.findall(texto) if not _TELEFONE_OK.fullmatch(n)]
    ruins += [
        s for s in _SITE.findall(texto)
        if s.lower() not in SITES_REAIS and not s.lower().endswith(".test")
    ]
    return ruins + _REDE.findall(texto)


def test_nada_em_exemplos_parece_real():
    # O que o git conhece, mais o que ainda vai entrar: é o que se publica.
    saida = subprocess.run(
        ["git", "ls-files", "-z", "-co", "--exclude-standard", "exemplos"],
        cwd=RAIZ, capture_output=True, text=True,
    )
    arquivos = [RAIZ / a for a in saida.stdout.split("\0") if a] or [
        a for a in (RAIZ / "exemplos").rglob("*") if a.is_file()
    ]
    assert arquivos
    achados = {
        str(a.relative_to(RAIZ)): ruins
        for a in arquivos
        # O `@` do nome é a marca de `exemplos/llm/`, não e-mail.
        # Só texto de propósito: PDF e imagem não passam por esta conferência.
        if (ruins := suspeitos(f"{a.name.replace('@', ' ')}\n{a.read_text(encoding='utf-8')}"))
    }
    assert not achados


@pytest.mark.parametrize("texto", [
    "fulana@gmail.com", "ana@exemplo.com", "(11) 98765-4321", "11987654321", "+55 11 98765-4321",
    "(21) 90000-0001", "123.456.789-09", "12.345.678/0001-90", "https://empresa.com.br/vaga",
    "www.clinica.com", "linkedin.com/in/fulana",
])
def test_pega_o_que_parece_real(texto):
    assert suspeitos(f"contato: {texto}.")


@pytest.mark.parametrize("texto", [
    "ana@exemplo.com.br", "(11) 90000-0001", "https://ana.test/x", "de 2021 a 2023, 200 mil linhas",
    "R$ 8.000 a R$ 10.500", "2026-01-01",
])
def test_deixa_passar_o_ficticio(texto):
    assert suspeitos(texto) == []
