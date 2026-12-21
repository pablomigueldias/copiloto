"""O painel no celular, e o link do YouTube virando nota pela tela."""
from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.ui

TELAS = ["", "simulado", "modulos", "formatos", "conhecimento", "transcrever", "pendencias",
         "comercial", "comercial/empresas", "comercial/contatos", "comercial/negocios",
         "comercial/atividades", "comercial/base", "posts", "fila", "candidaturas",
         "candidaturas/linkedin"]


async def test_nenhuma_tela_vaza_no_celular(painel, servidor):
    p = painel
    await p.set_viewport_size({"width": 390, "height": 844})
    vazaram = {}
    for tela in TELAS:
        await p.goto(f"{servidor}/{tela}", wait_until="networkidle", timeout=60000)
        await p.wait_for_selector("main h1, main h2", timeout=30000)
        largura = await p.evaluate("document.documentElement.scrollWidth")
        if largura > 390:
            vazaram[tela or "hoje"] = [largura, await p.evaluate(
                """[...document.querySelectorAll('main *')]
                   .filter(e => e.getBoundingClientRect().right > 391
                                && !e.closest('.overflow-x-auto'))
                   .slice(0, 3).map(e => e.tagName + '.' + String(e.className).slice(0, 90))""")]
    assert not vazaram, json.dumps(vazaram, indent=1, ensure_ascii=False)


async def test_menu_do_celular_abre_navega_e_fecha(painel, servidor):
    p = painel
    await p.set_viewport_size({"width": 390, "height": 844})
    await p.goto(servidor, wait_until="networkidle")
    item = p.locator('aside nav a:has-text("Conhecimento")')
    assert not await item.is_visible()
    await p.get_by_role("button", name="Abrir o menu").click()
    await item.click()
    await p.wait_for_url("**/conhecimento")
    await item.wait_for(state="hidden")
    await p.get_by_role("button", name="Abrir o menu").click()
    await item.wait_for(state="visible")
    await p.keyboard.press("Escape")
    await item.wait_for(state="hidden")


async def test_link_na_tela_inicial_vira_nota(painel, servidor):
    p = painel
    enviados = []
    base = {"estado": "ocioso", "etapa": None, "fonte": "youtube", "titulo": None,
            "segundos": 0, "palavras": 0, "bloco": 0, "blocos": 0, "trechos": [],
            "erro": None, "sugestao": None}
    lendo = base | {"estado": "processando", "etapa": "baixando a legenda",
                    "titulo": "Índices no Postgres", "segundos": 600, "blocos": 2}

    async def youtube(rota):
        enviados.append(rota.request.post_data_json)
        await rota.fulfill(json=lendo)

    async def estado(rota):
        await rota.fulfill(json=lendo if enviados else base)

    await p.route("**/api/transcricao/youtube", youtube)
    await p.route("**/api/transcricao/estado", estado)
    await p.goto(servidor, wait_until="networkidle")
    campo = p.get_by_label("Perguntar às notas ou colar um link do YouTube")
    await campo.fill("https://youtu.be/jNQXAC9IVRw")
    await p.get_by_role("button", name="Criar nota").click()
    await p.wait_for_url("**/transcrever")
    await p.get_by_text("Índices no Postgres").wait_for()
    assert await p.get_by_text("baixando a legenda").is_visible()
    assert enviados == [{"link": "https://youtu.be/jNQXAC9IVRw"}]


async def test_pergunta_continua_indo_para_o_conhecimento(painel, servidor):
    p = painel
    await p.goto(servidor, wait_until="networkidle")
    await p.get_by_label("Perguntar às notas ou colar um link do YouTube").fill("o que é mvcc?")
    await p.get_by_role("button", name="Perguntar").click()
    await p.wait_for_url("**/conhecimento?q=*")
