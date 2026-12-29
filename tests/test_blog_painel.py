"""`proximos_passos`: o que a tela do blog manda fazer agora, e em que ordem."""
from __future__ import annotations

import uuid
from datetime import date, timedelta

import pytest

from app.dominios.blog.modelos import BlogPost
from app.dominios.blog.painel import M4_MINIMO, proximos_passos

SEGUNDA = date(2026, 12, 28)
TERCA = SEGUNDA + timedelta(days=1)


def _post(estado: str, **campos) -> BlogPost:
    base = {"titulo": estado, "corpo": "", "tags": [], "origem": [], "pilar": "ia-llms"}
    return BlogPost(id=uuid.uuid4(), estado=estado, **{**base, **campos})


def _tipos(posts, *, gerar_ok=True, candidatas=0) -> list[str]:
    passos = proximos_passos(posts, hoje=SEGUNDA, gerar_ok=gerar_ok, candidatas=candidatas)
    return [p.tipo for p in passos]


def test_o_que_esta_quase_no_ar_vem_primeiro():
    posts = [
        _post("pauta", origem=[{"vault": "x.md"}]),
        _post("rascunho", data_publicacao=TERCA),
        _post("publicado", linkedin_texto="oi", linkedin_em=SEGUNDA),
        _post("pronto"),
        _post("pronto", pr_numero=7),
    ]
    assert _tipos(posts) == ["publicar", "pr", "linkedin", "escrever", "gerar"]


@pytest.mark.parametrize("origem,gerar_ok,esperado", [
    ([], True, "origem"),
    ([{"vault": "x.md"}], True, "gerar"),
    ([{"vault": "x.md"}], False, "escrever"),
])
def test_a_pauta_pede_a_fonte_antes_do_rascunho(origem, gerar_ok, esperado):
    pauta = _post("pauta", origem=origem, data_publicacao=TERCA)
    assert _tipos([pauta], gerar_ok=gerar_ok) == [esperado]


def test_dois_rascunhos_abertos_seguram_a_proxima_pauta():
    posts = [_post("pauta"), *(_post("rascunho", data_publicacao=TERCA) for _ in range(3))]
    assert _tipos(posts) == ["escrever", "escrever"]


def test_divulgacao_so_e_cobrada_com_o_minimo_no_ar():
    publicados = [_post("publicado") for _ in range(M4_MINIMO)]
    assert "linkedin" not in _tipos(publicados[1:])
    assert _tipos(publicados).count("linkedin") == M4_MINIMO


def test_fila_vazia_e_terca_sem_post_sao_avisadas():
    assert _tipos([]) == ["pauta", "calendario"]
