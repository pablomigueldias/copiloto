"""A fila do dia: o que volta hoje, com os blocos da prova inteiros."""
from __future__ import annotations

import re
import uuid
from collections.abc import Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dominios.estudo.comum import (
    _com_relacoes,
    _em_estudo,
    hoje,
)
from app.dominios.estudo.modelos.agenda import Agenda
from app.dominios.estudo.modelos.questao import (
    Questao,
    Topico,
)

_ITEM_NA_ORIGEM = re.compile(r"(?:item|quest(?:ão|ao))\s+(\d+)", re.IGNORECASE)


_ITEM_E_RESTO = re.compile(r"\s*·?\s*(?:item|quest(?:ão|ao))\s+\d+.*$", re.IGNORECASE)


def _prova(origem: str | None) -> str:
    """A prova de onde o item saiu: a `origem` sem o "· item N" do fim."""
    return _ITEM_E_RESTO.sub("", origem or "").strip()


def chave_bloco(topico_id, origem: str | None, texto_base: str | None,
                comando: str | None) -> tuple | None:
    """A chave que junta os itens que dividem o mesmo enunciado.

    O enunciado compartilhado mora no `texto_base` quando há texto de apoio, e
    no `comando` quando a Quadrix põe a situação no próprio comando ("Um baralho
    comum é composto de 52 cartas... julgue os itens"). Os dois contam: só pelo
    texto, 393 itens desses saíam soltos e o item 2 aparecia longe do 1, que é
    de onde ele tira o sentido.

    A prova entra na chave porque um comando genérico ("julgue os itens a
    seguir") se repete entre provas diferentes, e o tópico porque o mesmo
    trecho pode ser reaproveitado em outro tópico — aí são dois blocos.
    """
    texto = (texto_base or "").strip() or (comando or "").strip()
    return (topico_id, _prova(origem), texto) if texto else None


def _bloco(q: Questao) -> tuple | None:
    return chave_bloco(q.topico_id, q.origem, q.texto_base, q.comando)


def ordem_na_prova(origem: str | None) -> int:
    achado = _ITEM_NA_ORIGEM.search(origem or "")
    return int(achado.group(1)) if achado else 10**6


def _ordem_no_bloco(q: Questao) -> tuple[int, str]:
    """Dentro do bloco vale a ordem da prova, não a do agendamento.

    A `origem` termina em "item N" — ou "questão N", quando o bloco é de
    múltipla escolha e a prova numera assim (contrato do `cadastrar-questao.md`)
    —, e é esse N que põe o 16 antes do 18. Sem isto a ordenação por dificuldade
    embaralha o bloco: foi o que aconteceu em 06/09/2026 com o texto do
    COREN-PR, que veio 18, 16, 17.
    """
    return (ordem_na_prova(q.origem), q.origem or "")


async def _irmaos_por_bloco(
    session, questoes: Sequence[Questao]
) -> dict[tuple, list[Questao]]:
    """Todos os itens dos blocos representados em `questoes`, na ordem da prova.

    Traz **inclusive os que não venceram hoje**. É o ponto da coisa: reler
    quatro parágrafos para responder um item, e reler os mesmos quatro
    parágrafos duas semanas depois para responder o item seguinte, é pagar o
    custo do texto N vezes. Quando o bloco aparece, ele aparece inteiro.

    Responder adiantado conta igual — a tentativa entra no log e reagenda, como
    em qualquer treino fora da data.
    """
    chaves = {c for c in (_bloco(q) for q in questoes) if c is not None}
    if not chaves:
        return {}

    stmt = (
        _com_relacoes(select(Questao))
        .join(Agenda, Agenda.questao_id == Questao.id)
        .where(
            _em_estudo(),
            Questao.topico_id.in_({c[0] for c in chaves}),
            or_(
                func.btrim(Questao.texto_base).in_({c[2] for c in chaves}),
                func.btrim(Questao.comando).in_({c[2] for c in chaves}),
            ),
        )
    )
    blocos: dict[tuple, list[Questao]] = {}
    for q in (await session.scalars(stmt)).unique().all():
        chave = _bloco(q)
        if chave in chaves:
            blocos.setdefault(chave, []).append(q)
    for itens in blocos.values():
        itens.sort(key=_ordem_no_bloco)
    return blocos


async def fila(
    session: AsyncSession,
    *,
    topico_id: uuid.UUID | None = None,
    modulo_id: uuid.UUID | None = None,
    banca_id: uuid.UUID | None = None,
    questao_id: uuid.UUID | None = None,
    todas: bool = False,
    limite: int = 24,
) -> list[Questao]:
    """O que volta hoje, o que errei primeiro — com os blocos inteiros.

    A ordem não é cronológica: `total_erros` desc antes de `proxima_em` asc.
    Quem já errou entra na frente porque é onde a revisão rende — deixar as
    erradas para o fim da sessão é deixá-las para quando o cansaço chega.

    **Item que divide texto de apoio com outro não vem sozinho.** Um bloco de
    "julgue os itens" é uma leitura só; o agendamento, que trata cada item como
    uma questão independente, espalhava os seis por dias diferentes e cobrava a
    leitura do texto seis vezes. Então o que o agendamento escolhe é o BLOCO:
    basta um item vencer para os irmãos virem junto, na ordem da prova, até
    acabar. Quem decide a posição do bloco na fila é o item mais atrasado dele —
    o erro continua puxando para a frente.

    Por isso `limite` é piso, não teto: a fila nunca corta um bloco no meio.
    Ela para de abrir blocos novos ao alcançar o limite, e termina o que abriu.

    `todas=True` ignora o agendamento. Existe porque abrir um tópico e não poder
    responder nada — porque o algoritmo decidiu que hoje não é o dia — é a tela
    dizendo não a quem quer estudar. Responder fora da data **conta igual**: a
    tentativa entra no log e reagenda. A repetição espaçada me diz o mínimo que
    eu preciso rever, não o máximo que eu posso.

    `questao_id` é a exceção: é o botão "responder" de UMA questão do acervo, e
    quem clica nele pediu aquela questão, não o bloco dela. Ela ignora a pausa
    da banca também: quem clicou em responder aquela questão já a viu na tela e
    não precisa que o filtro decida por ele.

    **Banca pausada não entra.** É para isso que ela existe: quando eu troco de
    concurso, a fila do dia tem de virar junto, senão a repetição espaçada me
    devolve todo dia uma prova que eu não vou fazer.
    """
    stmt = (
        _com_relacoes(select(Questao))
        .join(Agenda, Agenda.questao_id == Questao.id)
        .order_by(
            Agenda.total_erros.desc(),
            Agenda.proxima_em.asc(),
            Questao.dificuldade.asc(),
        )
        .limit(limite)
    )
    if not todas and questao_id is None:
        stmt = stmt.where(Agenda.proxima_em <= hoje())
    if questao_id:
        stmt = stmt.where(Questao.id == questao_id)
    else:
        stmt = stmt.where(_em_estudo())
    if banca_id:
        stmt = stmt.where(Questao.banca_id == banca_id)
    if topico_id:
        stmt = stmt.where(Questao.topico_id == topico_id)
    if modulo_id:
        stmt = stmt.join(Topico, Topico.id == Questao.topico_id).where(
            Topico.modulo_id == modulo_id
        )
    vencendo = list((await session.scalars(stmt)).unique().all())

    if questao_id is not None:
        return vencendo

    blocos = await _irmaos_por_bloco(session, vencendo)

    saida: list[Questao] = []
    vistos: set[uuid.UUID] = set()
    for q in vencendo:
        if q.id in vistos:  # já entrou junto com um irmão que veio antes
            continue
        if saida and len(saida) >= limite:
            break
        chave = _bloco(q)
        unidade = blocos.get(chave, [q]) if chave is not None else [q]
        saida.extend(unidade)
        vistos.update(x.id for x in unidade)
    return saida
