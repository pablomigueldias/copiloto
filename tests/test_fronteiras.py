"""As fronteiras do monólito modular.

- `app/core/` não conhece domínio nenhum.
- Um domínio não importa outro: o que dois precisam mora no `core`. Amarrar o
  comercial ao blog, por exemplo, faria um mudar por motivo do outro — e o dia
  de separar os dois ficaria caro.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "app"
DOMINIOS = sorted(p.parent.name for p in (APP / "dominios").glob("*/__init__.py"))


def _imports(arquivo: Path) -> list[str]:
    nomes = []
    for no in ast.walk(ast.parse(arquivo.read_text(encoding="utf-8"))):
        if isinstance(no, ast.Import):
            nomes += [a.name for a in no.names]
        elif isinstance(no, ast.ImportFrom):
            assert no.level == 0, f"{arquivo}: import relativo escapa deste teste"
            nomes += [f"{no.module}.{a.name}" for a in no.names]
    return nomes


def _fora(pasta: Path, permitidos: tuple[str, ...]) -> list[str]:
    return [
        f"{arquivo.relative_to(APP)}: {nome}"
        for arquivo in pasta.rglob("*.py")
        for nome in _imports(arquivo)
        if nome.split(".")[0] == "app" and not f"{nome}.".startswith(permitidos)
    ]


def test_core_nao_conhece_dominio():
    assert not _fora(APP / "core", ("app.core.",))


def test_a_lista_de_dominios_nao_ficou_vazia():
    assert {"blog", "candidatura", "comercial", "estudo", "transcricao"} <= set(DOMINIOS)


@pytest.mark.parametrize("dominio", DOMINIOS)
def test_dominio_so_importa_o_core_e_ele_mesmo(dominio):
    assert not _fora(APP / "dominios" / dominio, ("app.core.", f"app.dominios.{dominio}."))
