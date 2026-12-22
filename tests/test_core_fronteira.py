"""Fronteira do núcleo: `app/core/` não conhece domínio nenhum."""
from __future__ import annotations

from pathlib import Path

from tests.test_comercial_fronteira import _imports

CORE = Path(__file__).resolve().parents[1] / "app" / "core"


def test_core_so_importa_do_core():
    arquivos = list(CORE.rglob("*.py"))
    assert arquivos
    fora = [
        f"{arquivo.relative_to(CORE)}: {nome}"
        for arquivo in arquivos
        for nome in _imports(arquivo)
        if nome.split(".")[0] == "app" and not nome.startswith("app.core")
    ]
    assert not fora
