"""O repositório é público: os dados pessoais nunca moram dentro dele."""
import os
import subprocess
import sys
from pathlib import Path

from app.core.config import BASE_DIR, DATA_DIR

RAIZ = Path(__file__).resolve().parent.parent


def test_dados_da_sessao_ficam_fora_do_repo():
    assert not DATA_DIR.resolve().is_relative_to(BASE_DIR.resolve())


def test_sistema_nao_sobe_com_dados_dentro_do_repo():
    env = {**os.environ, "DADOS": str(RAIZ / "data")}
    r = subprocess.run(
        [sys.executable, "-c", "import app.core.config"], cwd=RAIZ, env=env, capture_output=True, text=True
    )
    assert r.returncode != 0 and "fica dentro do repositório" in r.stderr
