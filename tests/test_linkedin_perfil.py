"""A nota do perfil: conta de código onde dá, e nada inventado na reescrita."""
from __future__ import annotations

import json

import pytest

from app.core.auth.csrf import csrf_cookie_name
from app.core.llm import gateway
from app.core.llm.tipos import RespostaCrua
from app.dominios.candidatura import linkedin

COLADO = linkedin.Colado(
    titulo="Desenvolvedor Python",
    sobre="Automatizo processos com Python e FastAPI. Reduzi um relatório de 3 h para 20 min.",
    cargo_atual="Analista na Sechat. Cuido do Zoho One.",
)
BOA = {
    "notas": {
        "titulo": {"pontos": 99, "motivo": "É só o cargo."},
        "sobre_abertura": {"pontos": 5, "motivo": "Começa por mim."},
        "sobre_corpo": {"pontos": "6", "motivo": "Tem número."},
        "cargo_atual": {"pontos": -4, "motivo": "Só tarefa."},
    },
    "titulos": ["Automatizo processos com Python | relatório de 3 h em 20 min"],
    "sobre": "Seu relatório toma 3 h? Eu fiz um cair para 20 min com FastAPI.",
    "cargo_atual": "- Cuido do Zoho One. {{FALTA: quantas pessoas usam?}}",
}


class Falso:
    nome = "falso"

    def __init__(self, *respostas: dict) -> None:
        self.respostas = list(respostas)
        self.prompts: list[str] = []

    async def gerar(self, prompt, *, modelo, json_mode=False, temperatura=None, opcoes=None):
        self.prompts.append(prompt)
        r = self.respostas.pop(0) if len(self.respostas) > 1 else self.respostas[0]
        return RespostaCrua(texto=json.dumps(r, ensure_ascii=False), modelo=modelo)


@pytest.fixture(autouse=True)
def restaura():
    yield
    gateway.usar_provider(None)


def test_a_rubrica_soma_100():
    assert sum(i.maximo for i in linkedin.TEXTO + linkedin.MARCADOS) == 100


def test_marcados_sao_conta_de_codigo():
    tudo = {"destaques": 9, "recomendacoes": 3, "ativo": True, "banner": True,
            "foto": True, "competencias": True, "contato": True}
    assert sum(n["pontos"] for n in linkedin.notas_marcadas(tudo)) == 50
    assert sum(n["pontos"] for n in linkedin.notas_marcadas({})) == 0


async def test_nota_fica_no_intervalo_e_campo_vazio_vale_zero():
    falso = Falso(BOA)
    gateway.usar_provider(falso)
    r = await linkedin.avaliar(COLADO, {"banner": True})

    pontos = {n["id"]: n["pontos"] for n in r["notas"]}
    assert pontos["titulo"] == 12  # o modelo disse 99
    assert pontos["cargo_atual"] == 0  # o modelo disse -4
    assert pontos["historico"] == 0  # não colei nada
    assert r["total"] == 12 + 5 + 6 + 6
    perdas = [n["maximo"] - n["pontos"] for n in r["notas"]]
    assert perdas == sorted(perdas, reverse=True)
    assert len(falso.prompts) == 1  # nada a corrigir
    assert all(not x["avisos"] for x in r["reescritas"])
    assert r["reescritas"][-1]["faltas"] == 1
    assert r["usou_perfil_mestre"] is False


async def test_numero_e_tecnologia_inventados_voltam_ao_modelo():
    ruim = {**BOA, "sobre": "Atendi 40 clientes com Kubernetes."}
    falso = Falso(ruim, BOA)
    gateway.usar_provider(falso)
    r = await linkedin.avaliar(COLADO, {})

    assert "número que não está no perfil: 40" in falso.prompts[1]
    assert "kubernetes" in falso.prompts[1].lower()
    assert all(not x["avisos"] for x in r["reescritas"])


def test_palavra_comum_depois_da_barra_nao_e_tecnologia():
    fatos = linkedin._fatos_de("Dev com Python", None)
    assert linkedin.checar("Dev | Aplicações com Python", fonte="", fatos=fatos) == []
    assert linkedin.checar("Dev | Sistemas com Kubernetes", fonte="", fatos=fatos)


async def test_se_o_modelo_insiste_vira_aviso():
    gateway.usar_provider(Falso({**BOA, "sobre": "Atendi 40 clientes."}))
    r = await linkedin.avaliar(COLADO, {})
    sobre = next(x for x in r["reescritas"] if x["campo"] == "sobre")
    assert sobre["avisos"] == ["número que não está no perfil: 40"]


async def test_email_nao_sai_da_maquina():
    falso = Falso(BOA)
    gateway.usar_provider(falso)
    await linkedin.avaliar(linkedin.Colado(titulo="Dev Python", sobre="fulano@exemplo.com"), {})
    assert "fulano@exemplo.com" not in falso.prompts[0]


async def test_api_exige_sessao_e_texto(client, usuario):
    corpo = {"titulo": COLADO.titulo, "sobre": COLADO.sobre}
    assert (await client.post("/api/linkedin/perfil", json=corpo)).status_code in (401, 403)

    u, senha = usuario
    await client.post("/api/auth/login", json={"email": u.email, "senha": senha})
    csrf = {"X-CSRF-Token": client.cookies.get(csrf_cookie_name())}
    gateway.usar_provider(Falso(BOA))
    assert (await client.post("/api/linkedin/perfil", json={}, headers=csrf)).status_code == 422
    r = await client.post("/api/linkedin/perfil", json=corpo, headers=csrf)
    assert r.status_code == 200
    assert r.json()["notas"]
