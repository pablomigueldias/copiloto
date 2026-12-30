"""As rotas de estudo por HTTP: o que a tela recebe e o código de cada erro.

As regras (agenda, fila, simulado) têm teste próprio em `test_estudo.py` e
`test_simulado*.py`; aqui se confere o contrato com o front.
"""
from __future__ import annotations

import uuid

import pytest

from app.core.auth.csrf import csrf_cookie_name

NINGUEM = uuid.uuid4()


@pytest.fixture
async def api(logado):
    logado.headers["X-CSRF-Token"] = logado.cookies.get(csrf_cookie_name())
    return logado


@pytest.fixture
async def topico(api) -> dict:
    m = await api.post("/api/estudo/modulos", json={"nome": "Banco de dados"})
    assert m.status_code == 201, m.text
    t = await api.post(
        f"/api/estudo/modulos/{m.json()['id']}/topicos", json={"nome": "Normalização"}
    )
    assert t.status_code == 201, t.text
    return {"id": t.json()["id"], "modulo_id": m.json()["id"]}


@pytest.fixture
async def questao(api, topico) -> dict:
    r = await api.post("/api/estudo/questoes", json={
        "topico_id": topico["id"], "formato": "certo_errado",
        "enunciado": "A 3FN elimina dependência transitiva.", "gabarito": "C",
        "explicacao": "É a definição da 3FN.",
    })
    assert r.status_code == 201, r.text
    return r.json()


async def test_a_fila_esconde_o_gabarito_e_a_resposta_o_mostra(api, questao):
    fila = (await api.get("/api/estudo/fila")).json()
    assert [q["id"] for q in fila["itens"]] == [questao["id"]]
    assert fila["itens"][0]["gabarito"] is None

    r = await api.post(f"/api/estudo/questoes/{questao['id']}/responder", json={"resposta": "E"})
    assert r.status_code == 200, r.text
    assert r.json()["acertou"] is False
    assert r.json()["gabarito"] == "C"

    assert (await api.get("/api/estudo/fila")).json()["total"] == 0
    historico = (await api.get(f"/api/estudo/questoes/{questao['id']}/historico")).json()
    assert [h["acertou"] for h in historico] == [False]


async def test_corrige_adia_e_apaga_a_questao(api, questao):
    url = f"/api/estudo/questoes/{questao['id']}"
    r = await api.patch(url, json={"enunciado": "A 3FN remove dependência transitiva."})
    assert r.json()["enunciado"].startswith("A 3FN remove")

    r = await api.post(f"{url}/adiar", json={"dias": 5})
    assert (r.status_code, r.json()["estado"]) == (200, "adiada")

    assert (await api.delete(url)).status_code == 200
    assert (await api.get(url)).status_code == 404


async def test_modulo_com_questao_so_sai_com_confirmacao(api, topico, questao):
    """Apagar leva o histórico junto: sem dizer que quer, é 409."""
    url = f"/api/estudo/modulos/{topico['modulo_id']}"
    assert (await api.delete(url)).status_code == 409
    assert (await api.get(f"/api/estudo/questoes/{questao['id']}")).status_code == 200


async def test_nome_repetido_da_409(api, topico):
    r = await api.post("/api/estudo/modulos", json={"nome": "Banco de dados"})
    assert r.status_code == 409


async def test_resposta_que_nao_cabe_no_formato_da_422(api, questao):
    r = await api.post(f"/api/estudo/questoes/{questao['id']}/responder", json={"resposta": "D"})
    assert r.status_code == 422


@pytest.mark.parametrize("metodo,caminho,corpo", [
    ("GET", f"/questoes/{NINGUEM}", None),
    ("PATCH", f"/questoes/{NINGUEM}", {"enunciado": "x"}),
    ("DELETE", f"/questoes/{NINGUEM}", None),
    ("POST", f"/questoes/{NINGUEM}/responder", {"resposta": "C"}),
    ("POST", f"/questoes/{NINGUEM}/adiar", {}),
    ("DELETE", f"/modulos/{NINGUEM}", None),
    ("DELETE", f"/topicos/{NINGUEM}", None),
    ("DELETE", f"/bancas/{NINGUEM}", None),
    ("GET", f"/simulado/{NINGUEM}", None),
    ("GET", f"/simulado/{NINGUEM}/resultado", None),
    ("GET", f"/simulado/reforco/{NINGUEM}", None),
    ("POST", f"/simulado/{NINGUEM}/entregar", None),
    ("GET", f"/simulado-edital/{NINGUEM}", None),
    ("GET", f"/simulado-edital/{NINGUEM}/resultado", None),
    ("POST", f"/simulado-edital/{NINGUEM}/entregar", None),
])
async def test_o_que_nao_existe_da_404(api, metodo, caminho, corpo):
    r = await api.request(metodo, f"/api/estudo{caminho}", json=corpo)
    assert r.status_code == 404, r.text


async def test_simulado_sem_acervo_diz_o_motivo(api):
    for rota in ("simulado", "simulado-edital"):
        assert (await api.get(f"/api/estudo/{rota}")).status_code == 200
        r = await api.post(f"/api/estudo/{rota}")
        assert r.status_code == 422
        assert r.json()["detail"]
