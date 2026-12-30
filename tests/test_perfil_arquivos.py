"""O perfil em pasta: o que escrevo à mão é o que os agentes leem."""
from __future__ import annotations

import pytest

from app.dominios.candidatura import perfil_arquivos as pa

CURSOS = """# recado
certificacoes:
  Bancos de dados:
    - nome: SQL Básico
      tema: SQL
      emissao: 05/03/2025
      numero: "007"
      arquivo: sub/sql.pdf
  Programação:
    - nome: Python 3
      tema: Python
      ano: 2024
      cadastro: false
"""


@pytest.fixture
def pasta(tmp_path):
    for nome in pa.ARQUIVOS:
        (tmp_path / nome).write_text("")
    (tmp_path / pa.CURSOS).write_text(CURSOS)
    (tmp_path / "4-habilidades.yaml").write_text("habilidades:\n  Linguagens:\n    Python: Copiloto\n    SQL: Curso\n")
    (tmp_path / "6-dados-pessoais.yaml").write_text("cadastro:\n  RG: 123456789\n")
    return tmp_path


def test_le_a_pasta_como_um_perfil_so(pasta):
    p = pa.ler(pasta)
    assert p["habilidades"] == [{"nome": "Python", "onde_usou": "Copiloto"}, {"nome": "SQL", "onde_usou": "Curso"}]
    assert p["certificacoes"][0] == {"nome": "SQL Básico", "tema": "SQL", "emissao": "05/03/2025", "numero": "007",
                                     "ano": 2025, "prova": "data/certificados/sub/sql.pdf"}
    assert p["cadastro"] == {"RG": "123456789"}


def test_curso_novo_entra_na_area_do_tema_e_nada_se_perde(pasta):
    antes = pa.ler(pasta)["certificacoes"]
    novo = {"nome": "SQL Avançado", "tema": "SQL", "ano": 2026, "prova": "data/certificados/b.pdf"}
    outro = {"nome": "Excel", "tema": "Planilhas"}
    pa.gravar_cursos([*antes, novo, outro], pasta)
    assert pa.ler(pasta)["certificacoes"] == [antes[0], novo, antes[1], outro]
    assert (pasta / pa.CURSOS).stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("nome,texto,recado", [
    ("3-projetos.yaml", "projetos:\n  - nome: 'aberto\n", "linha"),
    ("3-projetos.yaml", "projeto: []\n", "projeto"),
    ("4-habilidades.yaml", "habilidades: [Python]\n", "grupo"),
])
def test_erro_de_escrita_diz_onde_e_nao_importa(pasta, nome, texto, recado):
    (pasta / nome).write_text(texto)
    with pytest.raises(pa.PerfilInvalido, match=recado):
        pa.ler(pasta)


def test_arquivo_que_falta_nao_apaga_a_parte_dele(pasta):
    (pasta / "3-projetos.yaml").unlink()
    with pytest.raises(pa.PerfilInvalido, match="3-projetos"):
        pa.ler(pasta)
