"""Leitura de markdown do Obsidian: frontmatter e título. Usado pelo blog e
pelos scripts de nota."""
from __future__ import annotations

import re
from pathlib import Path

# Pastas que nunca são nota minha.
IGNORAR = {
    "node_modules", ".git", ".venv", "venv", "__pycache__", ".next", "dist",
    "build", ".ruff_cache", ".pytest_cache", "site-packages", ".cache",
    "target", "vendor", ".obsidian", ".trash", ".claude",
}

_FRONTMATTER = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_H1 = re.compile(r"^#\s+(.+)$", re.MULTILINE)


def _frontmatter(texto: str) -> tuple[dict, str]:
    """Lê o frontmatter YAML sem depender de PyYAML.

    Só `chave: valor` e listas simples — que é o que o Obsidian escreve. Um
    parser completo aqui seria uma dependência para ler quatro linhas.
    """
    m = _FRONTMATTER.match(texto)
    if not m:
        return {}, texto

    dados: dict = {}
    chave_lista: str | None = None
    for linha in m.group(1).splitlines():
        if not linha.strip():
            continue
        if linha.lstrip().startswith("- ") and chave_lista:
            dados.setdefault(chave_lista, []).append(linha.split("-", 1)[1].strip())
            continue
        if ":" in linha:
            chave, _, valor = linha.partition(":")
            chave, valor = chave.strip(), valor.strip()
            if not valor:
                chave_lista = chave
                dados[chave] = []
            else:
                chave_lista = None
                if valor.startswith("[") and valor.endswith("]"):
                    dados[chave] = [v.strip().strip("\"'") for v in valor[1:-1].split(",") if v.strip()]
                else:
                    dados[chave] = valor.strip("\"'")
    return dados, texto[m.end():]


def _titulo(frontmatter: dict, corpo: str, arquivo: Path) -> str:
    """Frontmatter → primeiro H1 → nome do arquivo.

    O H1 antes do nome do arquivo porque `n.md` e `04 - Classificação.md`
    dizem muito menos que o título que a pessoa escreveu dentro.
    """
    do_fm = frontmatter.get("title") or frontmatter.get("titulo")
    if do_fm:
        return str(do_fm)
    h1 = _H1.search(corpo)
    return h1.group(1).strip() if h1 else arquivo.stem
