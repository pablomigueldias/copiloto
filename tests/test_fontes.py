"""Frontmatter e título das notas do Obsidian (blog e scripts de nota)."""
from pathlib import Path

from app.conhecimento.fontes import _frontmatter, _titulo


def test_frontmatter_sai_do_corpo_com_lista_inline_e_em_linhas():
    fm, corpo = _frontmatter("---\ntitulo: Minha nota\ntags: [rag, postgres]\nlista:\n  - a\n  - b\n---\n\n# Cabeçalho\n")
    assert fm == {"titulo": "Minha nota", "tags": ["rag", "postgres"], "lista": ["a", "b"]}
    assert corpo == "# Cabeçalho\n"


def test_sem_frontmatter_devolve_o_texto_inteiro():
    assert _frontmatter("# Só corpo") == ({}, "# Só corpo")


def test_titulo_frontmatter_depois_h1_depois_arquivo():
    arq = Path("04 - nota.md")
    assert _titulo({"titulo": "Do FM"}, "# H1", arq) == "Do FM"
    assert _titulo({}, "texto\n# Do H1\n", arq) == "Do H1"
    assert _titulo({}, "sem título", arq) == "04 - nota"
