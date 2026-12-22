"""Liga a caixa de e-mail às candidaturas. Pergunta a senha sem mostrá-la.

    .venv/bin/python scripts/conectar_email.py

Testa antes de gravar, e grava só no `.env` desta máquina.
"""
from __future__ import annotations

import sys
from getpass import getpass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import BASE_DIR  # noqa: E402
from app.dominios.candidatura import caixa  # noqa: E402

PADRAO = "contato@pabloortiz.dev"


def gravar(arquivo: Path, valores: dict[str, str]) -> None:
    linhas = arquivo.read_text().splitlines() if arquivo.exists() else []
    linhas = [x for x in linhas if x.split("=", 1)[0].strip() not in valores]
    # Aspas simples: no .env, senha com # ou $ seria cortada ou trocada.
    linhas += [f"{k}='{v}'" for k, v in valores.items()]
    arquivo.write_text("\n".join(linhas) + "\n")
    arquivo.chmod(0o600)


def main() -> int:
    usuario = input(f"E-mail [{PADRAO}]: ").strip() or PADRAO
    senha = getpass("Senha desse e-mail (não aparece na tela): ")
    if "'" in senha or "\\" in senha:
        print("Esta senha tem ' ou \\, que o arquivo de configuração não aceita. Troque-a antes.")
        return 1
    try:
        caixa.conectar(usuario, senha).logout()
    except caixa.EmailErro as e:
        print(f"Não deu certo: {e}")
        return 1
    gravar(BASE_DIR / ".env", {"EMAIL_USUARIO": usuario, "EMAIL_SENHA": senha})
    print("Conectado. Reinicie o Copiloto para começar a ler: ./scripts/copiloto.sh down && "
          "./scripts/copiloto.sh up")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
