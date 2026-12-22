"""O simulado do edital, num navegador de verdade.

Entrar pelo menu (sem "Revisar" nele), ver que só a matéria estudada entra,
marcar C, E e deixar em branco pela folha, entregar, ler a nota líquida e o
desempenho semanal do tópico.
"""
from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from app.core.db.session import get_session
from app.dominios.estudo import servico
from app.dominios.estudo import simulado_edital as sim
from app.dominios.estudo.modelos.questao import Modulo, Topico
from tests.apoio import na_sessao

pytestmark = pytest.mark.ui

SHOTS = Path(__file__).resolve().parent.parent.parent / "logs" / "ui-simulado"


def sem_erros(pagina):
    assert not pagina.erros_de_js, f"JS quebrou: {pagina.erros_de_js}"


async def _topico(modulo: str, nome: str, n: int) -> uuid.UUID:
    async with get_session() as s:
        mod = Modulo(nome=modulo, trilha="concurso")
        s.add(mod)
        await s.flush()
        top = Topico(modulo_id=mod.id, nome=nome)
        s.add(top)
        await s.commit()
        tid = top.id
    for i in range(n):
        await na_sessao(servico.criar_questao, {
            "topico_id": tid, "formato": "certo_errado",
            "comando": "Julgue o item a seguir.",
            "enunciado": f"Afirmação de lógica número {i + 1}.",
            "alternativas": [], "afirmacoes": [], "gabarito": "C",
            "explicacao": f"Explicação do item {i + 1}.", "dificuldade": 2,
        })
    return tid


async def test_simulado_do_edital_pela_tela(painel, monkeypatch):
    SHOTS.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(sim, "_disparar", lambda ids: 0)
    tid = await _topico("Matemática e raciocínio lógico", "Lógica proposicional", 12)
    await _topico("Língua portuguesa", "Crase", 5)
    # Estudar uma questão do tópico é o que o põe no simulado.
    q = (await na_sessao(servico.listar, topico_id=tid))[1][0]
    await na_sessao(servico.responder, q.id, resposta="C")

    assert not await painel.is_visible('aside nav a:has-text("Revisar")')
    await painel.screenshot(path=str(SHOTS / "0-hoje.png"), full_page=True)

    await painel.click('aside nav a:has-text("Simulado")')
    await painel.wait_for_selector('button:has-text("Começar o simulado")', timeout=60000)
    corpo = await painel.inner_text("body")
    assert "10 de 120 itens" in corpo.replace("\n", " ") or "10 DE 120 ITENS" in corpo
    assert "Lógica proposicional" in corpo
    assert "Ainda fora do simulado" in corpo.replace("\n", " ") or "AINDA FORA" in corpo
    await painel.screenshot(path=str(SHOTS / "1-entrada.png"), full_page=True)

    await painel.click('button:has-text("Começar o simulado")')
    await painel.wait_for_selector("text=Folha de respostas", timeout=60000)
    # 1–6 certos, 7–8 errados, 9–10 em branco.
    for n in range(8):
        await painel.wait_for_selector(f"text=Item {n + 1}", timeout=10000)
        await painel.click(f'button:has-text("{"Certo" if n < 6 else "Errado"}")')
        await painel.click('button:has-text("Próxima")')
    await painel.screenshot(path=str(SHOTS / "2-prova.png"), full_page=True)
    assert await painel.is_visible("text=8 marcados · 2 em branco")

    await painel.click('main button:has-text("Entregar") >> nth=-1')
    await painel.click('button:has-text("entregar e ver a nota")')
    await painel.wait_for_selector("text=Por tópico", timeout=60000)
    await painel.screenshot(path=str(SHOTS / "3-resultado.png"), full_page=True)
    corpo = await painel.inner_text("body")
    assert "6 certos − 2 erros = +4" in corpo
    assert "Explicação do item" in corpo

    await painel.click('a:has-text("← Simulado")')
    await painel.wait_for_selector("text=Simulados feitos", timeout=60000)
    await painel.screenshot(path=str(SHOTS / "4-desempenho.png"), full_page=True)
    corpo = await painel.inner_text("body")
    assert "40%" in corpo, "aproveitamento semanal = (6 − 2) / 10"
    sem_erros(painel)
