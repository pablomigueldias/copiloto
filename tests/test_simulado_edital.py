"""O simulado do edital do COREN-SP: cresce com o estudo, nota líquida da Quadrix.

A divisão das vagas e a escolha das questões são funções puras; o resto (o que
libera matéria, a correção, o desempenho semanal) roda contra o Postgres.
"""
from __future__ import annotations

import random
import uuid
from collections import Counter

from app.core.db.session import get_session
from app.dominios.estudo import edital_coren as edital
from app.dominios.estudo import servico
from app.dominios.estudo import simulado_edital as sim
from app.dominios.estudo.modelos.questao import Modulo, Topico
from tests.apoio import na_sessao

# ── Puras ────────────────────────────────────────────────────────────────


def test_edital_tem_120_itens_e_os_minimos_da_prova():
    assert edital.TOTAL_ITENS == 120
    assert edital.ITENS_AREA == {"basicos": 40, "complementares": 30, "especificos": 50}
    assert edital.MINIMOS == {"basicos": 10, "complementares": 8, "especificos": 12}
    assert edital.MINIMO_TOTAL == 34


def test_cotas_seguem_o_peso_e_devolvem_o_que_falta():
    c = sim.cotas({"comb": 35, "prop": 20, "arg": 15}, 10, {"comb": 50, "prop": 50, "arg": 50})
    assert sum(c.values()) == 10
    assert c["comb"] > c["prop"] >= c["arg"]
    # Tópico com só 2 questões devolve as vagas que não consegue preencher.
    c = sim.cotas({"comb": 35, "prop": 20}, 10, {"comb": 2, "prop": 50})
    assert c == {"comb": 2, "prop": 8}
    # Ninguém tem mais nada: a matéria sai menor, sem laço infinito.
    assert sim.cotas({"a": 1}, 10, {"a": 3}) == {"a": 3}


def test_um_topico_so_leva_a_materia_inteira():
    assert sim.cotas({"prop": 20}, 10, {"prop": 18}) == {"prop": 10}


def test_inedita_antes_da_usada_e_erro_volta_ate_30_por_cento():
    tid = uuid.uuid4()
    cands = [sim.Candidata(uuid.uuid4(), tid) for _ in range(20)]
    hist = sim.Historico()
    usadas = cands[:10]
    for n, c in enumerate(usadas, 1):
        hist.uso[c.id] = 1
        hist.ultimo[c.id] = n
    hist.pendentes = {c.id for c in usadas[:6]}  # errei 6 delas

    pegas = sim.escolher(cands, 10, hist, random.Random(1))
    revisao = [c for c, r in pegas if r]
    assert len(revisao) == 3, "no máximo 30% da cota volta por erro"
    novas = [c for c, _ in pegas if hist.uso[c.id] == 0]
    assert len(novas) == 7, "o resto sai das inéditas"


def test_itens_do_mesmo_texto_ficam_juntos():
    tid = uuid.uuid4()
    pegas = [(sim.Candidata(uuid.uuid4(), tid, "texto A"), False) for _ in range(4)]
    pegas += [(sim.Candidata(uuid.uuid4(), tid, None), False) for _ in range(4)]
    ordem = sim.ordenar_caderno(pegas, random.Random(5))
    pos = [i for i, (c, _) in enumerate(ordem) if c.bloco == "texto A"]
    assert pos == list(range(pos[0], pos[0] + 4))


def test_bloco_entra_inteiro_e_na_ordem_da_prova():
    """O item 2 não cai sem o 1, nem antes dele."""
    tid = uuid.uuid4()
    bloco = [sim.Candidata(uuid.uuid4(), tid, "baralho", ordem=n) for n in (27, 24, 26, 25)]
    soltas = [sim.Candidata(uuid.uuid4(), tid) for _ in range(10)]
    for semente in range(20):
        rng = random.Random(semente)
        pegas = sim.escolher(bloco + soltas, 6, sim.Historico(), rng)
        ids = {c.id for c, _ in pegas}
        assert len(pegas) == 6
        dentro = [c for c in bloco if c.id in ids]
        assert len(dentro) in (0, 4), "o bloco vem inteiro ou não vem"
        ordem = sim.ordenar_caderno(pegas, rng)
        nums = [c.ordem for c, _ in ordem if c.bloco == "baralho"]
        assert nums == sorted(nums)
        if nums:
            i = next(i for i, (c, _) in enumerate(ordem) if c.bloco == "baralho")
            assert [c.ordem for c, _ in ordem[i:i + 4]] == [24, 25, 26, 27]


def test_bloco_maior_que_a_cota_entra_pelo_comeco():
    tid = uuid.uuid4()
    bloco = [sim.Candidata(uuid.uuid4(), tid, "texto", ordem=n) for n in (3, 1, 2)]
    pegas = sim.escolher(bloco, 2, sim.Historico(), random.Random(0))
    assert sorted(c.ordem for c, _ in pegas) == [1, 2]


def test_subtopicos_dividem_o_peso_do_pai():
    rlm = edital.POR_CHAVE["rlm"]
    subs, origens = edital._mapa()
    filhos = [s for (m, _), s in subs.items()
              if m == rlm.modulo and s.pai == "Números e divisibilidade"]
    assert "MMC e MDC" in {s.nome for s in filhos}
    assert abs(sum(rlm.peso(s.nome) for s in filhos) - rlm.peso("Números e divisibilidade")) < 1e-9
    assert "conjuntos numéricos" in rlm.edital_de("MMC e MDC")
    # Todo pai do mapa existe no quadro do edital: sem isso o peso cairia em 1.
    for (modulo, _), s in subs.items():
        assert s.pai in {t.nome for t in edital.POR_MODULO[modulo].topicos}, s.pai
    assert all(destino in subs for destino in origens.values())


# ── Com o banco ──────────────────────────────────────────────────────────


async def _topico(modulo: str, nome: str, n: int, gabarito: str = "C") -> uuid.UUID:
    async with get_session() as s:
        from sqlalchemy import select
        mod = await s.scalar(select(Modulo).where(Modulo.nome == modulo))
        if mod is None:
            mod = Modulo(nome=modulo, trilha="concurso")
            s.add(mod)
            await s.flush()
        top = Topico(modulo_id=mod.id, nome=nome)
        s.add(top)
        await s.commit()
        tid = top.id
    for i in range(n):
        await na_sessao(servico.criar_questao, {
            "topico_id": tid, "formato": "certo_errado", "enunciado": f"{nome} {i}",
            "alternativas": [], "afirmacoes": [], "gabarito": gabarito, "dificuldade": 2,
        })
    return tid


async def _estudar(topico_id: uuid.UUID) -> None:
    """Responde uma questão do tópico no estudo — é isso que o libera."""
    q = (await na_sessao(servico.listar, topico_id=topico_id))[1][0]
    await na_sessao(servico.responder, q.id, resposta="C")


async def test_so_entra_materia_estudada_com_os_itens_da_prova(monkeypatch):
    monkeypatch.setattr(sim, "_disparar", lambda ids: 0)
    prop = await _topico("Matemática e raciocínio lógico", "Lógica proposicional", 18)
    await _topico("Matemática e raciocínio lógico", "Análise combinatória e probabilidade", 30)
    await _topico("Língua portuguesa", "Crase", 30)

    est = await na_sessao(sim.estado)
    assert est["proximo"]["itens"] == 0

    await _estudar(prop)
    est = await na_sessao(sim.estado)
    assert [m["materia"] for m in est["proximo"]["materias"]] == ["rlm"]
    assert est["proximo"]["itens"] == 10, "RLM tem 10 itens na prova"
    assert est["proximo"]["materias"][0]["topicos"][0]["nome"] == "Lógica proposicional"
    assert {f["materia"] for f in est["faltam"]} == {"pt", "en", "comp", "esp"}

    s = await na_sessao(sim.iniciar, semente=3)
    dados = await na_sessao(sim.obter, s.id)
    assert dados["total"] == 10
    assert all(it["questao"]["gabarito"] is None for it in dados["itens"])
    assert all(it["topico"] is None for it in dados["itens"])


async def test_nota_liquida_certo_mais_um_errado_menos_um_branco_zero(monkeypatch):
    disparos = []
    monkeypatch.setattr(sim, "_disparar", lambda ids: disparos.append(ids) or 0)
    prop = await _topico("Matemática e raciocínio lógico", "Lógica proposicional", 12, "C")
    await _estudar(prop)
    s = await na_sessao(sim.iniciar, semente=1)
    for ordem in range(1, 7):
        await na_sessao(sim.marcar, s.id, ordem, "C")   # 6 certos
    for ordem in range(7, 9):
        await na_sessao(sim.marcar, s.id, ordem, "E")   # 2 erros
    # 9 e 10 em branco
    r = await na_sessao(sim.finalizar, s.id)
    assert (r["certos"], r["erros"], r["brancos"], r["liquido"]) == (6, 2, 2, 4)
    basicos = r["areas"][0]
    assert basicos["area"] == "basicos" and basicos["liquido"] == 4
    assert basicos["corte"] == 2.5, "10 de 40 itens básicos → 1/4 do mínimo de 10"
    assert all(it["questao"]["gabarito"] == "C" for it in r["itens"])

    # Sobraram 2 inéditas para uma cota de 10: a entrega pediu questões novas.
    assert len(disparos) == 1

    est = await na_sessao(sim.estado)
    linha = est["desempenho"]["topicos"][0]
    assert linha["topico"] == "Lógica proposicional"
    cel = linha["semanas"][-1]
    assert (cel["certos"], cel["erros"], cel["brancos"], cel["liquido"]) == (6, 2, 2, 4)
    assert cel["aproveitamento"] == 40.0


async def test_segundo_simulado_usa_as_ineditas_e_traz_o_erro_de_volta(monkeypatch):
    monkeypatch.setattr(sim, "_disparar", lambda ids: 0)
    prop = await _topico("Matemática e raciocínio lógico", "Lógica proposicional", 30, "C")
    await _estudar(prop)
    s1 = await na_sessao(sim.iniciar, semente=1)
    for ordem in range(1, 11):
        await na_sessao(sim.marcar, s1.id, ordem, "E")  # errei tudo
    await na_sessao(sim.finalizar, s1.id)
    primeira = {it["questao"]["id"] for it in (await na_sessao(sim.obter, s1.id))["itens"]}

    s2 = await na_sessao(sim.obter, (await na_sessao(sim.iniciar, semente=2)).id)
    ids2 = [it["questao"]["id"] for it in s2["itens"]]
    repetidas = [i for i in ids2 if i in primeira]
    assert len(repetidas) == 3, "30% voltam por erro, 70% são inéditas"
    assert Counter(ids2).most_common(1)[0][1] == 1


async def test_marcar_so_aceita_c_e_ou_branco_e_nao_depois_de_entregar(monkeypatch):
    monkeypatch.setattr(sim, "_disparar", lambda ids: 0)
    prop = await _topico("Matemática e raciocínio lógico", "Lógica proposicional", 12)
    await _estudar(prop)
    s = await na_sessao(sim.iniciar, semente=1)
    try:
        await na_sessao(sim.marcar, s.id, 1, "A")
        raise AssertionError("aceitou alternativa que não existe em C/E")
    except sim.EstadoInvalido:
        pass
    await na_sessao(sim.finalizar, s.id)
    try:
        await na_sessao(sim.marcar, s.id, 1, "C")
        raise AssertionError("marcou depois de entregar")
    except sim.EstadoInvalido:
        pass


async def test_aplicar_topicos_move_a_questao_com_o_historico(monkeypatch):
    from scripts.aplicar_topicos_coren import aplicar
    monkeypatch.setattr(sim, "_disparar", lambda ids: 0)
    modulo = "Matemática e raciocínio lógico"
    origens = [o for o, d in edital._mapa()[1].items() if d == (modulo, "MMC e MDC")]
    amplo = await _topico(modulo, "Números e divisibilidade", 0)
    for o in origens:
        await na_sessao(servico.criar_questao, {
            "topico_id": amplo, "formato": "certo_errado", "enunciado": o, "origem": o,
            "alternativas": [], "afirmacoes": [], "gabarito": "C", "dificuldade": 2,
        })
    await _estudar(amplo)
    s = await na_sessao(sim.iniciar, semente=1)
    await na_sessao(sim.finalizar, s.id)

    assert await aplicar() == (len(origens), 1)
    assert await aplicar() == (0, 0), "rodar de novo não muda nada"

    (m,) = await na_sessao(servico.modulos)
    (t,) = m["topicos"]
    assert (t["nome"], t["pai"]) == ("MMC e MDC", "Números e divisibilidade")
    est = await na_sessao(sim.estado)
    assert est["proximo"]["materias"][0]["topicos"][0]["nome"] == "MMC e MDC", "segue liberado"
    assert est["desempenho"]["topicos"][0]["topico"] == "MMC e MDC"


async def test_subtopico_irmao_nao_estudado_fica_fora_do_simulado(monkeypatch):
    """Fiz MMC; geometria é do mesmo pai, mas eu nem vi — não pode cair."""
    monkeypatch.setattr(sim, "_disparar", lambda ids: 0)
    modulo = "Matemática e raciocínio lógico"
    mmc = await _topico(modulo, "MMC e MDC", 4)
    geo = await _topico(modulo, "Geometria: distância, área e volume", 8)

    q = (await na_sessao(servico.listar, topico_id=mmc))[1][0]
    await na_sessao(servico.responder, q.id, resposta="E")  # errar também conta como visto
    (m,) = await na_sessao(servico.modulos)
    assert {t["nome"]: (t["feitas"], t["questoes"]) for t in m["topicos"]} == {
        "MMC e MDC": (1, 4), "Geometria: distância, área e volume": (0, 8)}
    s = await na_sessao(sim.iniciar, semente=1)
    r = await na_sessao(sim.finalizar, s.id)
    assert r["total"] == 4, "menor que os 10 da prova, mas só com o que já vi"
    assert {it["topico"] for it in r["itens"]} == {"MMC e MDC"}

    await _estudar(geo)
    nomes = {t["nome"] for m in (await na_sessao(sim.estado))["proximo"]["materias"]
             for t in m["topicos"]}
    assert nomes == {"MMC e MDC", "Geometria: distância, área e volume"}
