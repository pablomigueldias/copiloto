"""Trocar a abertura do LinkedIn mexe só no primeiro parágrafo.

A resposta do gerador é simulada no navegador: o que se testa é a tela.
"""
from __future__ import annotations

import json

import pytest

from app.core.db.session import na_sessao
from app.dominios.blog import servico

pytestmark = pytest.mark.ui

RESTO = "O meio do texto.\n\nhttps://pabloortiz.dev/blog/um-rag"


async def test_clicar_numa_abertura_troca_so_o_primeiro_paragrafo(painel, servidor):
    post = await na_sessao(servico.criar, titulo="Um RAG", pilar="ia-llms")
    await na_sessao(servico.salvar,
        post.id, {"slug": "um-rag", "corpo": "Corpo.", "linkedin_texto": f"Abertura A.\n\n{RESTO}"}
    )
    await na_sessao(servico.mudar_estado, post.id, "publicado")

    async def gerado(rota):
        await rota.fulfill(
            content_type="application/json",
            body=json.dumps({
                "texto": f"Abertura A.\n\n{RESTO}",
                "pendentes": [],
                "motivo": "É a cena do post.",
                "aberturas": [
                    {"formula": 9, "nome": "Cena com fala", "texto": "Abertura A.", "escolhida": True},
                    {"formula": 17, "nome": "Âncora de tempo", "texto": "Abertura B.", "escolhida": False},
                ],
            }),
        )

    async def situacao(rota):
        await rota.fulfill(
            content_type="application/json",
            body=json.dumps({"disponivel": True, "motivo": None, "modelo": "falso"}),
        )

    await painel.route("**/api/blog/*/linkedin", gerado)
    await painel.route("**/api/blog/geracao", situacao)
    await painel.goto(f"{servidor}/posts/{post.id}")

    await painel.get_by_role("button", name="gerar de novo").click()
    outra = painel.get_by_role("button", name="Âncora de tempo")
    await outra.click()

    assert await outra.get_attribute("aria-pressed") == "true"
    texto = painel.get_by_placeholder("gere ou escreva aqui")
    assert await texto.input_value() == f"Abertura B.\n\n{RESTO}"
    assert await painel.get_by_text("É a cena do post.").is_visible()
    assert painel.erros_de_js == []
