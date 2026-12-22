"""Conta o projeto e atualiza a tabela de números dos dois READMEs.

    python scripts/numeros.py

Só conta o que qualquer um confere com o repositório na mão: nada do banco pessoal.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))


def arquivos(*padroes: str) -> list[Path]:
    saida = subprocess.check_output(["git", "ls-files", "-z", *padroes], cwd=RAIZ, text=True)
    return [RAIZ / f for f in saida.split("\0") if f]


def linhas(fs: list[Path]) -> int:
    return sum(len(f.read_text(encoding="utf-8").splitlines()) for f in fs)


def testes(marcador: str) -> int:
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-m", marcador],
        cwd=RAIZ, capture_output=True, text=True, check=True,
    )
    return int(re.search(r"(\d+)(?:/\d+)? tests collected", r.stdout)[1])


def contar() -> dict[str, int]:
    import app.api.main  # noqa: F401 — registra todas as tabelas
    from app.core.db.base import Base

    python = arquivos("app/*.py")
    acervo = [json.loads(f.read_text(encoding="utf-8")) for f in arquivos("data/estudo/*.json")]
    return {
        "testes": testes("not ui"),
        "navegador": testes("ui"),
        "python": linhas(python),
        "arquivos": len(python),
        "front": linhas(arquivos("web/src/*.ts", "web/src/*.tsx")),
        "telas": len(arquivos("web/src/app/*page.tsx")),
        "tabelas": len(Base.metadata.tables),
        "migrations": len(arquivos("alembic/versions/*.py")),
        "questoes": sum(len(d.get("questoes") or []) for d in acervo if isinstance(d, dict)),
    }


TABELAS = {
    "README.md": (",", """| | |
|---|---|
| **{testes} tests** + **{navegador} browser tests** | all run in CI on every PR |
| **{python} lines** of Python | {arquivos} files in `app/` |
| **{front} lines** of TypeScript | {telas} pages |
| **{tabelas} tables** | {migrations} hand-written migrations |
| **{questoes} study questions** | past exams and original ones, public dataset in `data/estudo/` |"""),
    "README.pt-BR.md": (".", """| | |
|---|---|
| **{testes} testes** + **{navegador} de navegador** | todos rodam no CI a cada PR |
| **{python} linhas** de Python | {arquivos} arquivos em `app/` |
| **{front} linhas** de TypeScript | {telas} telas |
| **{tabelas} tabelas** | {migrations} migrations escritas à mão |
| **{questoes} questões de estudo** | de provas e inéditas, acervo público em `data/estudo/` |"""),
}


def main() -> None:
    n = contar()
    for nome, (milhar, tabela) in TABELAS.items():
        novo = tabela.format(**{k: f"{v:,}".replace(",", milhar) for k, v in n.items()})
        caminho = RAIZ / nome
        texto, trocas = re.subn(
            r"(<!-- numeros -->\n).*?(\n<!-- /numeros -->)",
            lambda m, novo=novo: m[1] + novo + m[2],
            caminho.read_text(encoding="utf-8"), flags=re.S,
        )
        if trocas != 1:
            raise SystemExit(f"{nome}: esperava um bloco <!-- numeros -->, achei {trocas}")
        caminho.write_text(texto, encoding="utf-8")
    print(n)


if __name__ == "__main__":
    main()
