"""O dia a dia da candidatura na tela, do envio à resposta."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.core.db.session import get_session, na_sessao
from app.dominios.candidatura import vagas
from app.dominios.candidatura.acompanhamento import CandidaturaMensagem

pytestmark = pytest.mark.ui

JD = "Buscamos pessoa desenvolvedora com Python e FastAPI para o time de produto."


async def abrir(p):
    await p.reload(wait_until="domcontentloaded")
    await p.wait_for_selector("table tbody tr", timeout=60000)


async def test_cobrar_retorno_pela_tela(candidaturas):
    p = candidaturas
    v = await na_sessao(vagas.criar, descricao=JD, titulo="Dev Python", empresa="Acme")
    await na_sessao(vagas.registrar_evento,
        v.id, "enviada", ocorreu_em=datetime.now(UTC) - timedelta(days=9)
    )
    await abrir(p)
    assert await p.is_visible("text=Ver na plataforma se a candidatura andou")
    await p.click('button:has-text("Dev Python")')
    await p.wait_for_selector("text=Me candidatei à vaga de Dev Python na Acme", timeout=20000)
    busca = await p.get_attribute('a:has-text("achar recrutador")', "href")
    assert busca.endswith("keywords=recrutador%20Acme")
    await p.click('button:has-text("já fui atrás")')
    await p.wait_for_selector("aside >> text=Aguardar resposta", timeout=20000)
    assert p.erros_de_js == []


async def test_etapa_e_proximo_passo_vindos_do_email_e_desfazer(candidaturas):
    p = candidaturas
    v = await na_sessao(vagas.criar, descricao=JD, titulo="Dev Python", empresa="Acme")
    await na_sessao(vagas.registrar_evento, v.id, "enviada")
    ev = await na_sessao(vagas.registrar_evento, v.id, "entrevista", detalhe="Chamaram para conversar")
    async with get_session() as s:
        s.add(CandidaturaMensagem(
            vaga_id=v.id, canal="email", remetente="rh@acme.com", assunto="Entrevista",
            texto="Vamos conversar?", recebida_em=datetime.now(UTC), tipo="entrevista",
            resumo="Chamaram para conversar", proximo_passo="Confirmar presença",
            status_anterior="candidatei", evento_id=ev.id,
        ))
        await s.commit()
    await abrir(p)
    assert await p.is_visible("table >> text=Confirmar presença")
    await p.click('button:has-text("Dev Python")')
    await p.wait_for_selector('[aria-current="step"]:has-text("entrevista")', timeout=20000)
    await p.click('button:has-text("entendeu errado, desfazer")')
    await p.wait_for_selector('[aria-current="step"]:has-text("candidatei")', timeout=20000)
    assert p.erros_de_js == []


async def test_email_sem_vaga_pergunta_de_qual_e(candidaturas):
    p = candidaturas
    await na_sessao(vagas.criar, descricao=JD, titulo="Dev Python", empresa="Acme")
    async with get_session() as s:
        s.add(CandidaturaMensagem(
            canal="email", remetente="rh@x.com", assunto="Processo seletivo",
            texto="Retorno", recebida_em=datetime.now(UTC),
        ))
        await s.commit()
    await abrir(p)
    await p.wait_for_selector("text=De qual vaga é este e-mail?", timeout=20000)
    await p.click('button:has-text("não é de candidatura")')
    await p.wait_for_selector("text=De qual vaga é este e-mail?", state="detached", timeout=20000)
    assert p.erros_de_js == []


async def test_o_que_as_vagas_pedem_em_tres_listas(painel):
    from app.core.db.session import get_session
    from app.dominios.candidatura.modelos.vaga import Vaga

    async with get_session() as s:
        s.add(
            Vaga(
                titulo="Dev",
                descricao="x" * 60,
                analise_json={"stack": [], "resumo": "Criar agentes de IA"},
                match_json={
                    "obrigatorios": [
                        {"requisito": "Python", "tenho": True},
                        {"requisito": "Kubernetes", "tenho": False},
                    ],
                    "desejaveis": [],
                },
            )
        )
        await s.commit()

    await painel.click('aside nav a:has-text("Candidaturas")')

    def secao(titulo: str):
        return painel.locator(f'section:has(> h2:text-is("{titulo}"))')

    faltam = secao("Conhecimentos que faltam")
    await faltam.locator("text=Kubernetes").first.wait_for(timeout=30000)
    assert await faltam.locator("text=Python").count() == 0
    assert await secao("O que o mercado pediu").locator('[aria-label="você tem"]').count() == 1
    projetos = await secao("Projetos que as vagas pediram").inner_text()
    assert "Agente de IA" in projetos and "nenhum projeto seu ainda" in projetos
    assert painel.erros_de_js == []
