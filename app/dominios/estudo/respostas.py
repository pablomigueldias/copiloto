"""Responder, adiar e o histórico de tentativas.

A regra que mora só aqui: **o agendamento usa a primeira tentativa do bloco.**
A tela deixa tentar de novo antes de revelar a resposta, e isso é bom para
aprender — mas acertar na segunda não é acertar. Se as duas contassem igual,
o intervalo cresceria com base numa memória que não existe, e a questão sumiria
por 35 dias por causa de um chute que deu certo na repescagem.

Toda tentativa vai para o log de qualquer jeito. O que muda entre a primeira e
as seguintes é só quem manda no `proxima_em`.
"""
from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logger import get_logger
from app.dominios.estudo import agendamento
from app.dominios.estudo.comum import (
    QuestaoNaoEncontrada,
    RespostaInvalida,
    _com_relacoes,
    hoje,
)
from app.dominios.estudo.modelos.agenda import Agenda, Tentativa
from app.dominios.estudo.modelos.questao import (
    LETRAS,
    Questao,
)

logger = get_logger()


def _estado(a: Agenda) -> agendamento.Estado:
    return agendamento.Estado(
        proxima_em=a.proxima_em,
        intervalo_dias=a.intervalo_dias,
        acertos_seguidos=a.acertos_seguidos,
        total_acertos=a.total_acertos,
        total_erros=a.total_erros,
        estado=a.estado,
    )


def _aplicar(a: Agenda, novo: agendamento.Estado, *, quando: datetime) -> None:
    a.proxima_em = novo.proxima_em
    a.intervalo_dias = novo.intervalo_dias
    a.acertos_seguidos = novo.acertos_seguidos
    a.total_acertos = novo.total_acertos
    a.total_erros = novo.total_erros
    a.estado = novo.estado
    a.ultima_em = quando


def _como_colunas(e: agendamento.Estado) -> dict:
    return {
        "proxima_em": e.proxima_em,
        "intervalo_dias": e.intervalo_dias,
        "acertos_seguidos": e.acertos_seguidos,
        "total_acertos": e.total_acertos,
        "total_erros": e.total_erros,
        "estado": e.estado,
    }


async def obter(session: AsyncSession, questao_id: uuid.UUID) -> Questao:
    q = await session.scalar(
        _com_relacoes(select(Questao)).where(Questao.id == questao_id)
    )
    if q is None:
        raise QuestaoNaoEncontrada(f"Questão {questao_id} não existe.")
    return q


def _valida_resposta(questao: Questao, resposta: str) -> str:
    r = (resposta or "").strip().upper()
    validas = ("C", "E") if questao.formato == "certo_errado" else LETRAS
    if r not in validas:
        raise RespostaInvalida(
            f"Resposta '{resposta}' inválida para {questao.formato}. "
            f"Use uma de {list(validas)}."
        )
    return r


async def responder(
    session: AsyncSession,
    questao_id: uuid.UUID,
    *,
    resposta: str,
    tentativa_n: int = 1,
    segundos: int | None = None,
) -> dict:
    """Grava a tentativa e, se for a primeira do bloco, reagenda.

    Devolve o gabarito e a nova data — a tela precisa dos dois para dizer
    "Certo. Volta em 7 dias, 28 de agosto" numa só resposta do servidor.
    """
    agora = datetime.now(UTC)
    questao = await session.scalar(
        _com_relacoes(select(Questao)).where(Questao.id == questao_id)
    )
    if questao is None:
        raise QuestaoNaoEncontrada(f"Questão {questao_id} não existe.")

    r = _valida_resposta(questao, resposta)
    acertou = r == questao.gabarito.upper()

    session.add(
        Tentativa(
            questao_id=questao.id,
            acertou=acertou,
            resposta=r,
            tentativa_n=max(1, tentativa_n),
            segundos=segundos,
            respondida_em=agora,
        )
    )

    agenda = questao.agenda
    if agenda is None:
        agenda = Agenda(
            questao_id=questao.id, **_como_colunas(agendamento.inicial(hoje()))
        )
        session.add(agenda)

    reagendou = tentativa_n <= 1
    if reagendou:
        _aplicar(
            agenda,
            agendamento.proximo_estado(_estado(agenda), acertou=acertou, hoje=hoje()),
            quando=agora,
        )

    await session.commit()
    logger.info(
        f"Estudo: questão {str(questao.id)[:8]} "
        f"{'certa' if acertou else 'errada'} (tentativa {tentativa_n})"
    )
    return {
        "acertou": acertou,
        "gabarito": questao.gabarito.upper(),
        "explicacao": questao.explicacao,
        "reagendou": reagendou,
        "proxima_em": agenda.proxima_em,
        "intervalo_dias": agenda.intervalo_dias,
        "estado": agenda.estado,
    }


async def adiar(session: AsyncSession, questao_id: uuid.UUID, *, dias: int | None = None) -> dict:
    agora = datetime.now(UTC)
    questao = await session.scalar(
        _com_relacoes(select(Questao)).where(Questao.id == questao_id)
    )
    if questao is None:
        raise QuestaoNaoEncontrada(f"Questão {questao_id} não existe.")

    agenda = questao.agenda
    if agenda is None:
        agenda = Agenda(
            questao_id=questao.id, **_como_colunas(agendamento.inicial(hoje()))
        )
        session.add(agenda)

    novo = (
        agendamento.adiada(_estado(agenda), hoje=hoje(), dias=dias)
        if dias
        else agendamento.adiada(_estado(agenda), hoje=hoje())
    )
    _aplicar(agenda, novo, quando=agora)
    await session.commit()
    return {
        "proxima_em": agenda.proxima_em,
        "intervalo_dias": agenda.intervalo_dias,
        "estado": agenda.estado,
    }


async def historico(session: AsyncSession, questao_id: uuid.UUID, *, limite: int = 50) -> Sequence[Tentativa]:
    return (
        await session.scalars(
            select(Tentativa)
            .where(Tentativa.questao_id == questao_id)
            .order_by(Tentativa.respondida_em.desc())
            .limit(limite)
        )
    ).all()
