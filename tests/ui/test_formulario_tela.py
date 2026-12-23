"""O painel ao lado do navegador da vaga. A janela é simulada: aqui importa a tela."""
from __future__ import annotations

import json
import re

import pytest

from app.core.db.session import na_sessao
from app.dominios.candidatura import vagas

pytestmark = pytest.mark.ui


def campo(id_, rotulo, situacao, **extra):
    return {"id": id_, "rotulo": rotulo, "tipo": "text", "opcoes": [], "obrigatorio": False,
            "atual": "", "chave": "pergunta", "valor": "", "situacao": situacao, "origem": "", "avisos": [], **extra}


async def test_da_vaga_ao_painel_responde_e_vai_para_a_proxima(candidaturas):
    p = candidaturas
    ids = []
    for titulo in ("Dev Python", "Dev FastAPI"):
        v = await na_sessao(vagas.criar, descricao="Vaga de Python. " * 5, titulo=titulo,
                            link="https://empresa.gupy.io/1")
        v = await na_sessao(vagas.obter, v.id)
        ids.append(str(v.id))
    abertas, respostas = [], []
    estado = {"aberto": False, "fase": "fechado", "aviso": "", "url": "", "pedir_site": "",
              "pausado": False, "escrevendo": False, "adicionar": {"curso": 3}, "vaga_id": None, "plataforma_id": None, "campos": []}

    async def api(rota):
        url = rota.request.url
        if url.endswith("/arquivos"):
            return await rota.fulfill(json=[])
        if url.endswith("/abrir"):
            abertas.append(rota.request.post_data_json)
            estado.update(aberto=True, fase="esperando", vaga_id=abertas[-1]["vaga_id"], campos=[
                campo("0-1", "Nome", "preenchido", atual="Ana Souza"),
                campo("0-3", "Seu nível?", "conferir", atual="Júnior", valor="Júnior"),
                campo("0-2", "Aceita viajar?", "perguntar", tipo="radio", opcoes=["Sim", "Não"]),
            ])
        if url.endswith("/responder"):
            respostas.append(rota.request.post_data_json)
            estado["campos"][2].update(situacao="preenchido", atual="Não")
        await rota.fulfill(content_type="application/json", body=json.dumps(estado))

    await p.context.route("**/api/formulario**", api)
    await p.context.route("**/api/formulario/**", api)
    await p.context.route(re.compile(r"/curriculo\?"), lambda r: r.fulfill(json={}))
    await p.reload()
    await p.get_by_role("button", name="Dev Python").click(timeout=60000)
    async with p.expect_popup() as nova:
        await p.get_by_role("button", name="Preencher candidatura").click()
    painel = await nova.value
    await painel.get_by_role("button", name="Preparar currículo e abrir").click(timeout=60000)
    await painel.get_by_text("Ana Souza").wait_for(timeout=20000)
    assert abertas[0]["vaga_id"] == ids[0] and abertas[0]["largura"] > 0

    assert await painel.get_by_role("button", name="Continuar a cadastrar cursos (3)").is_visible()
    await painel.get_by_label("Aceita viajar?").select_option("Não")
    await painel.get_by_role("button", name="Preencher", exact=True).click()
    await painel.get_by_text("Preenchidos (2)").wait_for(timeout=10000)
    assert await painel.get_by_label("Seu nível?").input_value() == "Júnior"
    assert respostas == [{"campo": "0-2", "valor": "Não", "guardar": True}]

    await painel.get_by_role("button", name="Enviei, próxima").click()
    await painel.wait_for_url(re.compile(ids[1]), timeout=20000)
    assert (await na_sessao(vagas.obter, ids[0])).status == "candidatei"


async def test_guarda_plataforma_e_recusa_linkedin(candidaturas):
    p = candidaturas
    await p.get_by_role("link", name="Plataformas").click()
    await p.get_by_label("Nome").fill("Gupy", timeout=60000)
    await p.get_by_label("Link do seu cadastro").fill("https://portal.gupy.io/perfil")
    await p.get_by_role("button", name="Guardar").click()
    await p.get_by_text("desatualizada", exact=True).wait_for(timeout=10000)
    assert await p.get_by_role("button", name="Atualizar as plataformas (1)").is_visible()
    assert p.erros_de_js == []
    await p.get_by_label("Nome").fill("LinkedIn")
    await p.get_by_label("Link do seu cadastro").fill("https://www.linkedin.com/in/eu")
    await p.get_by_role("button", name="Guardar").click()
    await p.get_by_text("fica de fora").wait_for(timeout=10000)
