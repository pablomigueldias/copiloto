"""Módulos: o tópico do edital é o pai, e cada linha diz quanto já foi feito."""
from __future__ import annotations

import pytest

from app.core.db.session import na_sessao
from app.dominios.estudo import servico
from tests.test_simulado_edital import _topico

pytestmark = pytest.mark.ui


async def test_pai_abre_os_subtopicos_com_as_feitas(painel):
    modulo = "Matemática e raciocínio lógico"
    mmc = await _topico(modulo, "MMC e MDC", 1)
    await _topico(modulo, "Geometria: distância, área e volume", 2)
    q = (await na_sessao(servico.listar, topico_id=mmc))[1][0]
    await na_sessao(servico.responder, q.id, resposta="E")

    await painel.goto(painel.url.split("/", 3)[0] + "//" + painel.url.split("/")[2] + "/modulos")
    pai = painel.locator('button:has-text("Números e divisibilidade")')
    await pai.wait_for()
    assert "Incompleto · 1 de 3, faltam 2" in await pai.inner_text()
    assert await painel.locator("text=MMC e MDC").count() == 0, "fechado até eu abrir"

    await pai.click()
    cartao = painel.locator("article", has=pai)
    corpo = await cartao.inner_text()
    assert "Operações com conjuntos numéricos" in corpo
    assert "Feito · 1 de 1" in corpo and "Não feito · 2 questões" in corpo
