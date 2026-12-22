"""A pretensão salarial: o modelo pesquisa, o código confere e faz a conta."""
from __future__ import annotations

import json
from datetime import datetime

import pytest

from app.core.db.session import get_session, na_sessao
from app.core.llm import gateway
from app.core.llm.providers.claude_cli import _links
from app.core.llm.tipos import RespostaCrua
from app.dominios.candidatura import salario, vagas
from app.dominios.candidatura.modelos.vaga import Vaga

JD = "Buscamos pessoa com Python e SQL. SEGREDO-DA-DESCRICAO.\nFaixa salarial: R$ 4.000 a R$ 5.000"


def fonte(url, minimo, maximo):
    return {"site": "S", "url": url, "cargo": "Analista Jr", "minimo": minimo, "maximo": maximo}


class Busca:
    nome = "falso"

    def __init__(self, fontes, links):
        self.fontes, self.links, self.prompt, self.opcoes = fontes, links, "", None

    async def gerar(self, prompt, *, modelo, opcoes=None, **_):
        self.prompt, self.opcoes = prompt, opcoes
        return RespostaCrua(
            texto=json.dumps({"fontes": self.fontes, "cargo_usado": "Analista de Dados"}),
            modelo=modelo, links=self.links,
        )


@pytest.fixture
def busca():
    def usar(fontes, links):
        p = Busca(fontes, links)
        gateway.usar_provider(p)
        return p

    gateway.resetar_breakers()
    yield usar
    gateway.usar_provider(None)
    gateway.resetar_breakers()


def test_fonte_que_a_busca_nao_trouxe_nao_conta():
    vistos = ["https://www.a.com/x?utm=1", "https://a.com/outra", "https://b.com/y"]
    boas = salario.fontes_validas([
        fonte("https://a.com/x/", 3000, 4000), fonte("https://inventado.com/z", 9000, 9900),
        fonte("https://b.com/y", 5000, 4000), fonte("https://b.com/y", 55, 80),
        fonte("javascript:alert(1)", 3000, 4000), "lixo",
        fonte("https://a.com/outra", 8000, 9000),  # o mesmo site não vota duas vezes
    ], vistos)
    assert [f["url"] for f in boas] == ["https://a.com/x/"]


def test_mediana_segura_o_site_otimista_e_aderencia_sobe_o_pedido():
    fontes = [fonte("a", 3000, 4000), fonte("b", 3200, 5000), fonte("c", 9000, 20000)]
    c = salario.calcular(fontes, 60)
    assert (c["piso"], c["teto"], c["pedir"]) == (3200, 5000, 4100)
    assert c["pedir_pj"] == 5700
    assert c["pedir"] < salario.calcular(fontes, 90)["pedir"] < c["teto"]


async def test_pesquisa_guarda_o_resultado_e_nao_manda_a_descricao(busca):
    p = busca([fonte("https://a.com", 3000, 4000), fonte("https://b.com", 3000, 5000)],
              ["https://a.com", "https://b.com"])
    v = await na_sessao(vagas.criar, descricao=JD, titulo="Analista de Dados", empresa="Datanova")
    r = await salario.pesquisar(v.id)
    assert p.opcoes == {"web": True}
    assert "SEGREDO" not in p.prompt and "Datanova" not in p.prompt
    assert r["na_vaga"] == "Faixa salarial: R$ 4.000 a R$ 5.000"
    assert (await na_sessao(vagas.obter, v.id)).salario_json == r


def test_vaga_sem_nivel_usa_o_meu_tempo_de_carreira():
    hoje = datetime(2026, 12, 20)

    def nivel(*periodos):
        return salario.nivel_por_experiencia([{"periodo": p} for p in periodos], hoje)

    assert nivel("10/2025 – atual", "04/2025 – 04/2026") == "júnior"
    assert nivel("01/2022 – atual") == "pleno" and nivel("01/2015 – 01/2020") == "sênior"
    assert nivel() == "júnior"


async def test_nivel_da_vaga_vale_mais_e_o_suposto_aparece(busca):
    fontes = [fonte("https://a.com", 3000, 4000), fonte("https://b.com", 3000, 5000)]
    p = busca(fontes, ["https://a.com", "https://b.com"])
    v = await na_sessao(vagas.criar, descricao=JD, titulo="Analista")
    for dito, nivel, suposto in (("nao_informado", "júnior", True), ("senior", "senior", False)):
        async with get_session() as s:
            (await s.get(Vaga, v.id)).analise_json = {"senioridade": dito}
            await s.commit()
        r = await salario.pesquisar(v.id)
        assert (r["nivel"], r["nivel_suposto"]) == (nivel, suposto)
        assert f"nível: {nivel}" in p.prompt


async def test_uma_fonte_so_nao_vira_sugestao(busca):
    busca([fonte("https://a.com", 3000, 4000)], ["https://a.com"])
    v = await na_sessao(vagas.criar, descricao=JD, titulo="Analista")
    with pytest.raises(salario.SemDados):
        await salario.pesquisar(v.id)
    assert (await na_sessao(vagas.obter, v.id)).salario_json is None


def test_links_vem_do_resultado_da_busca_e_nao_do_modelo():
    linhas = [
        json.dumps({"type": "assistant", "message": {"content": "https://inventado.com"}}),
        json.dumps({"type": "user", "message": {"content": [
            {"type": "tool_result", "content": 'Links: [{"title":"x","url":"https://a.com/b"}]'}
        ]}}),
    ]
    assert _links(linhas) == ["https://a.com/b"]
