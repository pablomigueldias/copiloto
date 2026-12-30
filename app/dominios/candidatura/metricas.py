"""O painel: o funil e o que está parado. O que as vagas pedem fica em `demanda`.

Tudo sai de `candidatura_evento` e de `pessoal_vagas`. Nenhuma inferência: contar é
trabalho de banco, e um LLM aqui só teria como acrescentar erro.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dominios.candidatura import acompanhamento
from app.dominios.candidatura.modelos.candidatura_evento import CandidaturaEvento
from app.dominios.candidatura.modelos.vaga import Vaga
from app.dominios.candidatura.vagas import DIAS_PARA_FOLLOWUP, followup_vencido

# A ordem do funil. Cada etapa conta as vagas que **chegaram** ali, mesmo que já
# tenham avançado: "10 enviadas, 3 responderam" só faz sentido assim.
FUNIL = ("salva", "analisada", "gerada", "enviada", "respondida", "entrevista")


@dataclass(slots=True)
class Metricas:
    funil: dict[str, int] = field(default_factory=dict)
    por_status: dict[str, int] = field(default_factory=dict)
    taxa_resposta: float | None = None
    dias_ate_resposta: float | None = None
    followup_vencido: int = 0
    para_fazer: int = 0
    paradas: list[dict] = field(default_factory=list)
    score_medio: float | None = None

    def como_json(self) -> dict:
        return asdict(self)


async def _funil(session: AsyncSession) -> dict[str, int]:
    linhas = await session.execute(
        select(
            CandidaturaEvento.evento,
            func.count(func.distinct(CandidaturaEvento.vaga_id)),
        ).group_by(CandidaturaEvento.evento)
    )
    contagem = {evento: int(n) for evento, n in linhas}
    return {etapa: contagem.get(etapa, 0) for etapa in FUNIL}


async def _tempo_ate_resposta(session: AsyncSession) -> float | None:
    """Média de dias entre enviar e receber a primeira resposta.

    Só das que responderam — misturar as sem resposta puxaria a média para o
    infinito e esconderia a informação.
    """
    envios = (
        select(
            CandidaturaEvento.vaga_id,
            func.min(CandidaturaEvento.ocorreu_em).label("em"),
        )
        .where(CandidaturaEvento.evento == "enviada")
        .group_by(CandidaturaEvento.vaga_id)
        .subquery()
    )
    respostas = (
        select(
            CandidaturaEvento.vaga_id,
            func.min(CandidaturaEvento.ocorreu_em).label("em"),
        )
        .where(CandidaturaEvento.evento.in_(("respondida", "entrevista", "recusada")))
        .group_by(CandidaturaEvento.vaga_id)
        .subquery()
    )
    media = await session.scalar(
        select(func.avg(respostas.c.em - envios.c.em))
        .select_from(envios)
        .join(respostas, respostas.c.vaga_id == envios.c.vaga_id)
    )
    return round(media.total_seconds() / 86400, 1) if media else None


async def _paradas(session: AsyncSession, *, dias: int = 14, limite: int = 10) -> list[dict]:
    """Vagas sem nenhum evento há muito tempo — o que caiu do radar."""
    corte = datetime.now(UTC) - timedelta(days=dias)

    ultimo = (
        select(
            CandidaturaEvento.vaga_id,
            func.max(CandidaturaEvento.ocorreu_em).label("em"),
        )
        .group_by(CandidaturaEvento.vaga_id)
        .subquery()
    )
    linhas = (
        await session.execute(
            select(Vaga, ultimo.c.em)
            .join(ultimo, ultimo.c.vaga_id == Vaga.id)
            .where(Vaga.status.notin_(("fim", "entrevista")), ultimo.c.em < corte)
            .order_by(ultimo.c.em)
            .limit(limite)
        )
    ).all()

    agora = datetime.now(UTC)
    return [
        {
            "vaga_id": str(v.id),
            "titulo": v.titulo,
            "empresa": v.empresa,
            "status": v.status,
            "parada_ha_dias": (agora - em).days,
        }
        for v, em in linhas
    ]


async def calcular(session: AsyncSession) -> Metricas:
    funil = await _funil(session)
    enviadas = funil.get("enviada", 0)

    # Vagas distintas: quem respondeu e depois chamou para entrevista é uma.
    responderam = int(await session.scalar(
        select(func.count(func.distinct(CandidaturaEvento.vaga_id)))
        .where(CandidaturaEvento.evento.in_(("respondida", "entrevista", "recusada")))
    ) or 0)
    por_status = {
        s: int(n)
        for s, n in await session.execute(
            select(Vaga.status, func.count()).group_by(Vaga.status)
        )
    }
    score_medio = await session.scalar(
        select(func.avg(Vaga.match_score)).where(Vaga.match_score.is_not(None))
    )

    return Metricas(
        funil=funil,
        por_status=por_status,
        taxa_resposta=round(100 * responderam / enviadas, 1) if enviadas else None,
        dias_ate_resposta=await _tempo_ate_resposta(session),
        followup_vencido=len(await followup_vencido(session, dias=DIAS_PARA_FOLLOWUP)),
        para_fazer=await acompanhamento.para_fazer(session),
        paradas=await _paradas(session),
        score_medio=round(float(score_medio), 1) if score_medio is not None else None,
    )
