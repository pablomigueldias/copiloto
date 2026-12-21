"""A tela da nota do LinkedIn. A resposta do modelo é simulada no navegador."""
from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.ui


async def test_cola_avalia_e_mostra_nota_e_reescrita(candidaturas):
    p = candidaturas
    await p.get_by_role("link", name="Nota do meu LinkedIn").click()
    await p.wait_for_selector('h1:has-text("Nota do meu LinkedIn")', timeout=60000)
    enviados = []

    async def avaliado(rota):
        enviados.append(rota.request.post_data_json)
        await rota.fulfill(content_type="application/json", body=json.dumps({
            "total": 41,
            "notas": [{"id": "titulo", "rotulo": "Título", "pontos": 3, "maximo": 12,
                       "motivo": "É só o cargo."}],
            "reescritas": [{"campo": "titulo", "rotulo": "Título", "texto": "Título novo",
                            "avisos": ["número que não está no perfil: 40"], "faltas": 0}],
            "usou_perfil_mestre": False,
        }))

    await p.route("**/api/linkedin/perfil", avaliado)
    botao = p.get_by_role("button", name="Avaliar")
    assert await botao.is_disabled()
    await p.get_by_label("Sobre", exact=True).fill("Automatizo processos com Python.")
    await p.get_by_label("Banner próprio").check()
    await p.get_by_label("Itens em Destaques").fill("2")
    await botao.click()

    await p.get_by_text("41").first.wait_for(timeout=10000)
    assert await p.get_by_text("É só o cargo.").is_visible()
    assert await p.get_by_text("Título novo").is_visible()
    assert await p.get_by_text("Confira antes de usar").is_visible()
    assert enviados[0]["banner"] is True and enviados[0]["destaques"] == 2
    assert p.erros_de_js == []
