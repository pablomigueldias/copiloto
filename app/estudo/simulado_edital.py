"""O simulado do edital do COREN-SP 2026: cresce com o que eu estudei.

    estudo um tópico (Módulos) → ele entra no simulado → a matéria dele entra
    com a quantidade de itens da prova → todas as matérias liberadas = prova
    completa de 120 itens

O que decide cada passo:

**O que entra.** Um tópico entra quando eu já respondi pelo menos uma questão
dele no estudo (`estudo_tentativa`). A matéria entra com o primeiro tópico
liberado e sempre com o número de itens da prova (`edital_coren.py`): RLM com
um tópico só já são 10 itens, todos dele. Os itens da matéria se dividem entre
os tópicos liberados pelo peso da banca (maior resto).

**Qual questão.** Só C/E, como na prova. Até 30% da cota de cada tópico vai
para as questões que eu errei ou deixei em branco na última vez que caíram no
simulado. O resto, primeiro as que nunca caíram em simulado; depois as que
caíram há mais tempo.

**A nota** é a do edital (11.4.3): certo +1, errado −1, branco 0. Os mínimos
(básicos 10, complementares 8, específicos 12, total 34) valem para a prova
inteira; num simulado parcial, a tela mostra o corte proporcional aos itens.

**Quando o estoque acaba.** Se um tópico tem menos questões inéditas (nunca
caídas em simulado) do que a cota dele, a entrega do simulado dispara a escrita
de questões novas no padrão Quadrix, presas ao subitem do edital
(`scripts/simulado/gerar_ineditas.py`). Até chegarem, o tópico repete as mais
antigas — o simulado nunca fica sem questão.
"""
from __future__ import annotations

import math
import os
import random
import subprocess
import sys
import uuid
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.config import BASE_DIR, settings
from app.db.models.estudo.agenda import Tentativa
from app.db.models.estudo.questao import Modulo, Questao, Topico
from app.db.models.estudo.simulado_edital import (
    GeracaoInedita,
    SimuladoEdital,
    SimuladoEditalItem,
)
from app.db.session import get_session
from app.estudo import edital_coren as edital
from app.estudo.servico import EstudoErro, _em_estudo, chave_bloco, ordem_na_prova
from app.utils.logger import get_logger

logger = get_logger()

FRACAO_REVISAO = 0.3
# Quantas questões cada pedido de inéditas escreve: dois blocos de cinco, como
# a Quadrix monta o caderno.
LOTE_INEDITAS = 10
SEMANAS_DESEMPENHO = 8


class SimuladoNaoEncontrado(EstudoErro):
    pass


class EstadoInvalido(EstudoErro):
    """Ação que o estado atual não permite (marcar item de simulado entregue...)."""


# ── A montagem, pura ─────────────────────────────────────────────────────

@dataclass(frozen=True)
class Candidata:
    id: uuid.UUID
    topico_id: uuid.UUID
    # Itens do mesmo texto (ou do mesmo comando) ficam juntos no caderno,
    # na ordem da prova (`ordem` é o "item N" da origem).
    bloco: object | None = None
    ordem: int = 0


@dataclass
class Historico:
    # Quantas vezes cada questão já caiu em simulado.
    uso: Counter = field(default_factory=Counter)
    # Número do último simulado em que a questão caiu.
    ultimo: dict = field(default_factory=dict)
    # Questões cuja última aparição foi erro ou branco.
    pendentes: set = field(default_factory=set)


@dataclass(frozen=True)
class Escolha:
    questao_id: uuid.UUID
    topico_id: uuid.UUID
    materia: str
    revisao: bool


def cotas(pesos: dict, vagas: int, disponivel: dict) -> dict:
    """Divide `vagas` pelos pesos (maior resto), sem passar do que cada um tem.

    O que um tópico não consegue preencher volta para os outros na volta
    seguinte; se ninguém tem mais nada, sobra vaga (a matéria sai menor).
    """
    cota = {k: 0 for k in pesos}
    restantes = vagas
    while restantes > 0:
        abertos = [k for k in pesos if disponivel.get(k, 0) > cota[k] and pesos[k] > 0]
        if not abertos:
            break
        total = sum(pesos[k] for k in abertos)
        exato = {k: restantes * pesos[k] / total for k in abertos}
        dados = 0
        for k in abertos:
            n = min(int(exato[k]), disponivel[k] - cota[k])
            cota[k] += n
            dados += n
        restantes -= dados
        if restantes <= 0:
            break
        ordem = sorted(
            (k for k in abertos if disponivel[k] > cota[k]),
            key=lambda k: (-(exato[k] - int(exato[k])), -pesos[k], str(k)),
        )
        if not ordem:
            break
        for k in ordem[:restantes]:
            cota[k] += 1
            restantes -= 1
    return cota


def _blocos(cands: Sequence[Candidata]) -> dict:
    """Cada candidata → os itens do bloco dela, na ordem da prova."""
    por: dict = defaultdict(list)
    for c in cands:
        por[c.bloco if c.bloco else ("solto", c.id)].append(c)
    for itens in por.values():
        itens.sort(key=lambda c: (c.ordem, str(c.id)))
    return {c.id: itens for itens in por.values() for c in itens}


def escolher(cands: Sequence[Candidata], n: int, hist: Historico,
             rng: random.Random) -> list[tuple[Candidata, bool]]:
    """As `n` questões de um tópico: (candidata, voltou_por_erro).

    A prioridade é por item (erro recente até 30%, depois inédita, depois a que
    caiu há mais tempo), mas o que entra é o BLOCO do item: os itens que dividem
    o enunciado vêm juntos, na ordem da prova, porque o segundo muitas vezes só
    faz sentido depois do primeiro. Bloco que não cabe inteiro fica para o fim,
    e aí entra pelo começo (item 1, 2...), nunca pelo meio.
    """
    if n <= 0:
        return []
    embaralhadas = sorted(cands, key=lambda c: rng.random())
    teto = math.floor(n * FRACAO_REVISAO)
    revisar = [c for c in embaralhadas if c.id in hist.pendentes]
    revisar.sort(key=lambda c: -hist.ultimo.get(c.id, 0))  # o erro mais recente primeiro
    primeiro = revisar[:teto]
    ja = {c.id for c in primeiro}
    resto = [c for c in embaralhadas if c.id not in ja]
    # Inédita antes de tudo; depois a que caiu há mais tempo.
    resto.sort(key=lambda c: (hist.uso[c.id] > 0, hist.ultimo.get(c.id, 0)))

    bloco_de = _blocos(cands)
    pegas: list[Candidata] = []
    usadas: set = set()
    adiados: list[list[Candidata]] = []
    for c in primeiro + resto:
        if len(pegas) >= n:
            break
        if c.id in usadas:
            continue
        unidade = [x for x in bloco_de[c.id] if x.id not in usadas]
        usadas.update(x.id for x in unidade)
        if len(unidade) <= n - len(pegas):
            pegas += unidade
        else:
            adiados.append(unidade)
    for unidade in adiados:
        if len(pegas) >= n:
            break
        pegas += unidade[: n - len(pegas)]
    return [(c, c.id in hist.pendentes) for c in pegas]


def ordenar_caderno(pegas: list[tuple[Candidata, bool]], rng: random.Random
                    ) -> list[tuple[Candidata, bool]]:
    """Embaralha os blocos; dentro do bloco, a ordem da prova."""
    grupos: dict = {}
    for c, rev in pegas:
        grupos.setdefault(c.bloco if c.bloco else ("solto", c.id), []).append((c, rev))
    unidades = list(grupos.values())
    rng.shuffle(unidades)
    saida = []
    for u in unidades:
        saida += sorted(u, key=lambda p: (p[0].ordem, str(p[0].id)))
    return saida


# ── Leitura do banco ─────────────────────────────────────────────────────

@dataclass
class TopicoEstudo:
    id: uuid.UUID
    nome: str
    materia: edital.Materia
    questoes: int = 0          # C/E em estudo
    ineditas: int = 0          # nunca caídas em simulado
    respondidas: int = 0       # tentativas no estudo
    liberado: bool = False


async def _topicos(session) -> dict[uuid.UUID, TopicoEstudo]:
    """Os tópicos dos módulos do edital, com estoque e se já estudei."""
    linhas = (await session.execute(
        select(Topico.id, Topico.nome, Modulo.nome)
        .join(Modulo, Modulo.id == Topico.modulo_id)
        .where(Topico.ativo.is_(True), Modulo.nome.in_(list(edital.POR_MODULO)))
    )).all()
    tops = {tid: TopicoEstudo(tid, nome, edital.POR_MODULO[mod]) for tid, nome, mod in linhas}
    if not tops:
        return tops
    ce = (Questao.formato == "certo_errado", _em_estudo(), Questao.topico_id.in_(list(tops)))
    for tid, n in (await session.execute(
        select(Questao.topico_id, func.count()).where(*ce).group_by(Questao.topico_id)
    )).all():
        tops[tid].questoes = n
    usadas = select(SimuladoEditalItem.questao_id)
    for tid, n in (await session.execute(
        select(Questao.topico_id, func.count()).where(*ce, Questao.id.notin_(usadas))
        .group_by(Questao.topico_id)
    )).all():
        tops[tid].ineditas = n
    for tid, n in (await session.execute(
        select(Questao.topico_id, func.count(Tentativa.id))
        .join(Tentativa, Tentativa.questao_id == Questao.id)
        .where(Questao.topico_id.in_(list(tops))).group_by(Questao.topico_id)
    )).all():
        tops[tid].respondidas = n
    for t in tops.values():
        t.liberado = t.respondidas > 0 and t.questoes > 0
    return tops


def _quadro(tops: dict[uuid.UUID, TopicoEstudo]) -> list[dict]:
    """O próximo simulado: matéria a matéria, quantos itens de cada tópico."""
    quadro = []
    for m in edital.MATERIAS:
        lib = [t for t in tops.values() if t.materia is m and t.liberado]
        if not lib:
            continue
        cota = cotas({t.id: m.peso(t.nome) for t in lib}, m.itens,
                     {t.id: t.questoes for t in lib})
        topicos = sorted(
            ({"id": str(t.id), "nome": t.nome, "itens": cota[t.id], "questoes": t.questoes,
              "ineditas": t.ineditas, "falta": max(0, cota[t.id] - t.ineditas)}
             for t in lib),
            key=lambda d: (-d["itens"], d["nome"]),
        )
        quadro.append({
            "materia": m.chave, "nome": m.nome, "area": m.area,
            "itens_edital": m.itens, "itens": sum(cota.values()), "topicos": topicos,
        })
    return quadro


async def _candidatas(session, topico_ids: Sequence[uuid.UUID]) -> dict:
    linhas = (await session.execute(
        select(Questao.id, Questao.topico_id, Questao.texto_base, Questao.comando,
               Questao.origem)
        .where(Questao.formato == "certo_errado", _em_estudo(),
               Questao.topico_id.in_(list(topico_ids)))
    )).all()
    por: dict[uuid.UUID, list[Candidata]] = defaultdict(list)
    for qid, tid, texto, comando, origem in linhas:
        por[tid].append(Candidata(qid, tid, chave_bloco(tid, origem, texto, comando),
                                  ordem_na_prova(origem)))
    return por


async def _historico(session) -> Historico:
    h = Historico()
    linhas = (await session.execute(
        select(SimuladoEditalItem.questao_id, SimuladoEdital.numero,
               SimuladoEditalItem.acertou, SimuladoEdital.estado)
        .join(SimuladoEdital, SimuladoEdital.id == SimuladoEditalItem.simulado_id)
        .order_by(SimuladoEdital.numero)
    )).all()
    for qid, numero, acertou, estado in linhas:
        h.uso[qid] += 1
        h.ultimo[qid] = numero
        if estado == "finalizado":
            if acertou:
                h.pendentes.discard(qid)
            else:
                h.pendentes.add(qid)
    return h


# ── O que a tela pede ────────────────────────────────────────────────────

def _corte(area: str | None, itens: int) -> float:
    """O mínimo do edital, proporcional aos itens deste simulado."""
    if area is None:
        return round(edital.MINIMO_TOTAL * itens / edital.TOTAL_ITENS, 1)
    return round(edital.MINIMOS[area] * itens / edital.ITENS_AREA[area], 1)


def _placar(itens: Sequence) -> dict:
    certos = sum(1 for it in itens if it.acertou is True)
    erros = sum(1 for it in itens if it.resposta is not None and it.acertou is False)
    brancos = sum(1 for it in itens if it.resposta is None)
    return {"itens": len(itens), "certos": certos, "erros": erros, "brancos": brancos,
            "liquido": certos - erros}


def _resumo(s: SimuladoEdital) -> dict:
    duracao = None
    if s.finalizado_em:
        duracao = int((s.finalizado_em - s.iniciado_em).total_seconds())
    total = len(s.itens)
    return {
        "id": str(s.id),
        "numero": s.numero,
        "estado": s.estado,
        "iniciado_em": s.iniciado_em,
        "finalizado_em": s.finalizado_em,
        "duracao_s": duracao,
        "total": total,
        "respondidas": sum(1 for it in s.itens if it.resposta),
        "certos": s.certos,
        "erros": s.erros,
        "brancos": s.brancos,
        "liquido": s.liquido,
        "corte": _corte(None, total),
        "materias": [q["nome"] for q in (s.composicao or [])],
    }


def _geracao_viva(g: GeracaoInedita) -> bool:
    if g.estado != "gerando":
        return False
    if datetime.now(UTC) - g.criado_em > timedelta(minutes=40):
        return False
    if not g.pid:
        return True
    try:
        os.kill(g.pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


async def _geracoes(session) -> dict[uuid.UUID, dict]:
    """O último pedido de inéditas de cada tópico."""
    gs = (await session.scalars(
        select(GeracaoInedita).order_by(GeracaoInedita.criado_em.desc()).limit(200)
    )).all()
    out: dict[uuid.UUID, dict] = {}
    for g in gs:
        if g.topico_id in out:
            continue
        estado = g.estado
        erro = g.erro
        if estado == "gerando" and not _geracao_viva(g):
            estado, erro = "erro", "A geração foi interrompida antes de terminar."
        out[g.topico_id] = {"estado": estado, "criadas": g.criadas, "erro": erro,
                            "em": g.concluido_em or g.criado_em}
    return out


async def estado() -> dict:
    """A página de entrada: o próximo simulado, o andamento e o histórico."""
    async with get_session() as s:
        andamento = await s.scalar(
            select(SimuladoEdital).where(SimuladoEdital.estado == "em_andamento"))
        tops = await _topicos(s)
        geracoes = await _geracoes(s)
        historico = (await s.scalars(
            select(SimuladoEdital).where(SimuladoEdital.estado == "finalizado")
            .order_by(SimuladoEdital.numero.desc()).limit(30)
        )).all()
    quadro = _quadro(tops)
    for mat in quadro:
        for t in mat["topicos"]:
            t["geracao"] = geracoes.get(uuid.UUID(t["id"]))
    liberadas = {q["materia"] for q in quadro}
    return {
        "em_andamento": _resumo(andamento) if andamento else None,
        "proximo": {
            "itens": sum(q["itens"] for q in quadro),
            "materias": quadro,
            "corte": _corte(None, sum(q["itens"] for q in quadro)),
        },
        "faltam": [
            {"materia": m.chave, "nome": m.nome, "itens": m.itens,
             "tem_modulo": any(t.materia is m for t in tops.values()),
             "topicos": sorted(t.nome for t in tops.values() if t.materia is m and t.questoes)}
            for m in edital.MATERIAS if m.chave not in liberadas
        ],
        "total_edital": edital.TOTAL_ITENS,
        "historico": [_resumo(x) for x in historico],
        "desempenho": await desempenho_semanal(),
    }


async def iniciar(*, semente: int | None = None) -> SimuladoEdital:
    """Monta e grava o próximo simulado. Devolve o em andamento, se houver."""
    rng = random.Random(semente)
    async with get_session() as s:
        andamento = await s.scalar(
            select(SimuladoEdital).where(SimuladoEdital.estado == "em_andamento"))
        if andamento is not None:
            return andamento
        tops = await _topicos(s)
        quadro = _quadro(tops)
        if not quadro:
            raise EstudoErro(
                "Nenhum tópico estudado ainda. Faça questões de um tópico em Módulos "
                "e ele entra no simulado."
            )
        hist = await _historico(s)
        cands = await _candidatas(s, [uuid.UUID(t["id"]) for q in quadro for t in q["topicos"]])
        caderno: list[Escolha] = []
        for q in quadro:
            pegas = []
            for t in q["topicos"]:
                pegas += escolher(cands[uuid.UUID(t["id"])], t["itens"], hist, rng)
            caderno += [Escolha(c.id, c.topico_id, q["materia"], rev)
                        for c, rev in ordenar_caderno(pegas, rng)]
        numero = (await s.scalar(select(func.max(SimuladoEdital.numero)))) or 0
        sim = SimuladoEdital(
            numero=numero + 1, estado="em_andamento",
            composicao=[{"materia": q["materia"], "nome": q["nome"], "itens": q["itens"],
                         "topicos": [{"nome": t["nome"], "itens": t["itens"]}
                                     for t in q["topicos"]]} for q in quadro],
        )
        s.add(sim)
        await s.flush()
        for i, e in enumerate(caderno, 1):
            s.add(SimuladoEditalItem(
                simulado_id=sim.id, questao_id=e.questao_id, topico_id=e.topico_id,
                ordem=i, materia=e.materia, topico=tops[e.topico_id].nome,
                revisao=e.revisao,
            ))
        await s.commit()
        logger.info(f"simulado do edital nº {sim.numero}: {len(caderno)} itens")
        return await s.get(SimuladoEdital, sim.id, populate_existing=True)


async def _carregar(session, simulado_id: uuid.UUID) -> SimuladoEdital:
    sim = await session.get(SimuladoEdital, simulado_id)
    if sim is None:
        raise SimuladoNaoEncontrado(str(simulado_id))
    return sim


def _questao_json(q: Questao, *, com_gabarito: bool) -> dict:
    return {
        "id": str(q.id),
        "formato": q.formato,
        "comando": q.comando,
        "enunciado": q.enunciado,
        "texto_base": q.texto_base,
        "texto_base_fonte": q.texto_base_fonte,
        "codigo": q.codigo,
        "linguagem": q.linguagem,
        "imagem": q.imagem,
        "imagem_alt": q.imagem_alt,
        "alternativas": [],
        "afirmacoes": q.afirmacoes or [],
        "banca": None,
        "origem": q.origem if com_gabarito else None,
        # Durante a prova, nem gabarito nem explicação saem do servidor.
        "gabarito": q.gabarito if com_gabarito else None,
        "explicacao": q.explicacao if com_gabarito else None,
    }


async def obter(simulado_id: uuid.UUID) -> dict:
    async with get_session() as s:
        sim = await _carregar(s, simulado_id)
        ids = [it.questao_id for it in sim.itens]
        qs = {q.id: q for q in (await s.scalars(
            select(Questao).where(Questao.id.in_(ids)))).unique().all()}
    fim = sim.estado == "finalizado"
    return {
        **_resumo(sim),
        "itens": [
            {
                "ordem": it.ordem,
                "materia": it.materia,
                "materia_nome": edital.POR_CHAVE[it.materia].nome,
                # O tópico só aparece depois: no topo da questão, ele é meia resposta.
                "topico": it.topico if fim else None,
                "revisao": it.revisao if fim else None,
                "resposta": it.resposta,
                "acertou": it.acertou,
                "questao": _questao_json(qs[it.questao_id], com_gabarito=fim),
            }
            for it in sim.itens
        ],
    }


async def marcar(simulado_id: uuid.UUID, ordem: int, resposta: str | None) -> dict:
    """Grava C, E ou branco (`None`). Sem correção."""
    if resposta is not None and resposta not in ("C", "E"):
        raise EstadoInvalido("A resposta é C, E ou em branco.")
    async with get_session() as s:
        sim = await _carregar(s, simulado_id)
        if sim.estado != "em_andamento":
            raise EstadoInvalido("O simulado já foi entregue.")
        item = next((it for it in sim.itens if it.ordem == ordem), None)
        if item is None:
            raise EstadoInvalido(f"O simulado não tem o item {ordem}.")
        item.resposta = resposta
        item.respondida_em = datetime.now(UTC) if resposta else None
        await s.commit()
        respondidas = sum(1 for it in sim.itens if it.resposta)
    return {"ordem": ordem, "resposta": resposta, "respondidas": respondidas}


async def finalizar(simulado_id: uuid.UUID) -> dict:
    """Entrega: corrige pela regra do edital e pede inéditas onde o estoque acabou."""
    async with get_session() as s:
        sim = await _carregar(s, simulado_id)
        if sim.estado != "em_andamento":
            raise EstadoInvalido("O simulado já foi entregue.")
        gab = dict((await s.execute(
            select(Questao.id, Questao.gabarito)
            .where(Questao.id.in_([it.questao_id for it in sim.itens]))
        )).all())
        for it in sim.itens:
            it.acertou = None if it.resposta is None else it.resposta == gab[it.questao_id]
        p = _placar(sim.itens)
        sim.certos, sim.erros, sim.brancos, sim.liquido = (
            p["certos"], p["erros"], p["brancos"], p["liquido"])
        sim.estado = "finalizado"
        sim.finalizado_em = datetime.now(UTC)
        await s.commit()
    try:
        await gerar_faltas()
    except Exception as e:  # a geração é extra: a entrega não pode falhar por ela
        logger.warning(f"simulado do edital: geração de inéditas não disparou: {e}")
    return await resultado(simulado_id)


async def resultado(simulado_id: uuid.UUID) -> dict:
    """A correção: nota líquida, área, matéria e tópico, e cada item com o porquê."""
    async with get_session() as s:
        sim = await _carregar(s, simulado_id)
        if sim.estado != "finalizado":
            raise EstadoInvalido("O simulado ainda não foi entregue.")
    dados = await obter(simulado_id)

    areas = []
    for a, nome in edital.AREAS.items():
        its = [it for it in sim.itens if edital.POR_CHAVE[it.materia].area == a]
        if its:
            areas.append({"area": a, "nome": nome, **_placar(its),
                          "corte": _corte(a, len(its)), "minimo_edital": edital.MINIMOS[a],
                          "itens_edital": edital.ITENS_AREA[a]})
    materias = []
    for m in edital.MATERIAS:
        its = [it for it in sim.itens if it.materia == m.chave]
        if not its:
            continue
        por_top: dict[str, list] = defaultdict(list)
        for it in its:
            por_top[it.topico].append(it)
        materias.append({
            "materia": m.chave, "nome": m.nome, **_placar(its),
            "topicos": sorted(({"topico": t, **_placar(v)} for t, v in por_top.items()),
                              key=lambda d: (d["liquido"] / d["itens"], d["topico"])),
        })
    return {
        **{k: v for k, v in dados.items() if k != "itens"},
        "areas": areas,
        "materias_resultado": materias,
        "minimo_total": edital.MINIMO_TOTAL,
        "itens": dados["itens"],
    }


# ── Desempenho semanal por tópico ────────────────────────────────────────

def _semana(quando: datetime) -> str:
    """Segunda-feira da semana (no fuso de quem estuda), em ISO."""
    d = quando.astimezone(ZoneInfo(settings.timezone)).date()
    return (d - timedelta(days=d.weekday())).isoformat()


async def desempenho_semanal(semanas: int = SEMANAS_DESEMPENHO) -> dict:
    """Tópico a tópico, semana a semana: itens, certos, erros, brancos e líquido."""
    async with get_session() as s:
        linhas = (await s.execute(
            select(SimuladoEdital.finalizado_em, SimuladoEditalItem.materia,
                   SimuladoEditalItem.topico, SimuladoEditalItem.resposta,
                   SimuladoEditalItem.acertou)
            .join(SimuladoEdital, SimuladoEdital.id == SimuladoEditalItem.simulado_id)
            .where(SimuladoEdital.estado == "finalizado")
        )).all()
    celulas: dict[tuple[str, str], dict] = {}
    materia_de: dict[str, str] = {}
    todas_semanas: set[str] = set()
    for quando, materia, topico, resposta, acertou in linhas:
        sem = _semana(quando)
        todas_semanas.add(sem)
        materia_de[topico] = materia
        c = celulas.setdefault((topico, sem), {"itens": 0, "certos": 0, "erros": 0, "brancos": 0})
        c["itens"] += 1
        if resposta is None:
            c["brancos"] += 1
        elif acertou:
            c["certos"] += 1
        else:
            c["erros"] += 1
    lista = sorted(todas_semanas)[-semanas:]
    ordem_mat = [m.chave for m in edital.MATERIAS]
    topicos = sorted(materia_de, key=lambda t: (ordem_mat.index(materia_de[t]), t))
    linhas_out = []
    for t in topicos:
        cel = []
        for sem in lista:
            c = celulas.get((t, sem))
            if c:
                c = {**c, "liquido": c["certos"] - c["erros"],
                     "aproveitamento": round(100 * (c["certos"] - c["erros"]) / c["itens"], 1)}
            cel.append(c)
        linhas_out.append({"topico": t, "materia": materia_de[t],
                           "materia_nome": edital.POR_CHAVE[materia_de[t]].nome,
                           "semanas": cel})
    return {"semanas": lista, "topicos": linhas_out}


# ── Questões inéditas quando o estoque acaba ─────────────────────────────

GERADOR = BASE_DIR / "scripts" / "simulado" / "gerar_ineditas.py"


def _disparar(ids: list[str]) -> int:
    """Sobe o gerador fora da API: leva minutos, a requisição não espera."""
    # Os testes (inclusive a API que a suíte de navegador sobe em outro
    # processo) não podem gastar uma geração de verdade a cada entrega.
    if os.environ.get("COPILOTO_INEDITAS") == "desligado":
        return 0
    log = BASE_DIR / "logs" / "ineditas"
    log.mkdir(parents=True, exist_ok=True)
    with (log / "disparos.log").open("a", encoding="utf-8") as saida:
        proc = subprocess.Popen(
            [sys.executable, str(GERADOR), *ids], cwd=BASE_DIR,
            stdin=subprocess.DEVNULL, stdout=saida, stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    return proc.pid


async def gerar(topico_ids: Sequence[uuid.UUID]) -> list[str]:
    """Pede um lote de inéditas para cada tópico (o que já está gerando fica)."""
    async with get_session() as s:
        tops = await _topicos(s)
        vivas = await _geracoes(s)
        pedidos = []
        for tid in topico_ids:
            t = tops.get(tid)
            if t is None:
                raise EstadoInvalido("Tópico fora do edital ou pausado.")
            if (vivas.get(tid) or {}).get("estado") == "gerando":
                continue
            g = GeracaoInedita(topico_id=tid, estado="gerando", pedidas=LOTE_INEDITAS,
                               antes=t.questoes)
            s.add(g)
            pedidos.append(g)
        if not pedidos:
            return []
        await s.commit()
        pid = _disparar([str(g.id) for g in pedidos])
        for g in pedidos:
            g.pid = pid
        await s.commit()
        nomes = [tops[g.topico_id].nome for g in pedidos]
    logger.info(f"inéditas: geração disparada para {', '.join(nomes)} (pid {pid})")
    return nomes


async def gerar_faltas() -> list[str]:
    """Todo tópico liberado com menos inéditas do que a cota do próximo simulado."""
    async with get_session() as s:
        quadro = _quadro(await _topicos(s))
    ids = [uuid.UUID(t["id"]) for q in quadro for t in q["topicos"] if t["falta"] > 0]
    return await gerar(ids) if ids else []
