"""Os contadores da tela inicial e da tela de Módulos."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.dominios.estudo import edital_coren as edital
from app.dominios.estudo.comum import (
    _em_estudo,
    _pausada,
    hoje,
)
from app.dominios.estudo.modelos.agenda import Agenda, Tentativa
from app.dominios.estudo.modelos.questao import (
    Modulo,
    Questao,
    Topico,
)


async def resumo(session: AsyncSession) -> dict:
    """Os números do topo da tela inicial.

    Os contadores de acervo e de agenda excluem banca pausada; `pausadas` existe
    justamente para dizer quanto ficou de fora. Sem esse número, trocar de
    concurso faria 96 questões evaporarem da tela sem explicação, e a primeira
    reação seria achar que o import quebrou.

    `respondidas_hoje` é a exceção e continua global: é um fato sobre o meu dia,
    não sobre o acervo ativo. Se eu respondi doze questões da Quadrix de manhã e
    pausei a banca à tarde, elas continuam respondidas.
    """
    h = hoje()
    total = await session.scalar(
        select(func.count(Questao.id)).where(_em_estudo())
    ) or 0
    pausadas = await session.scalar(
        select(func.count(Questao.id)).where(_pausada())
    ) or 0

    linhas = (
        await session.execute(
            select(Agenda.estado, func.count(Agenda.id))
            .join(Questao, Questao.id == Agenda.questao_id)
            .where(Agenda.proxima_em <= h, _em_estudo())
            .group_by(Agenda.estado)
        )
    ).all()
    por_estado = {estado: n for estado, n in linhas}

    vencendo = sum(por_estado.values())
    adiadas = await session.scalar(
        select(func.count(Agenda.id))
        .join(Questao, Questao.id == Agenda.questao_id)
        .where(Agenda.estado == "adiada", _em_estudo())
    ) or 0
    dominadas = await session.scalar(
        select(func.count(Agenda.id))
        .join(Questao, Questao.id == Agenda.questao_id)
        .where(Agenda.estado == "dominada", _em_estudo())
    ) or 0
    # `date(timestamptz)` no Postgres converte pelo `TimeZone` da sessão,
    # que é UTC — e a conta viraria às 21h de Brasília. `AT TIME ZONE`
    # explícito faz "respondidas hoje" bater com o "hoje" da fila.
    respondidas_hoje = await session.scalar(
        select(func.count(Tentativa.id)).where(
            func.date(
                func.timezone(settings.timezone, Tentativa.respondida_em)
            )
            == h
        )
    ) or 0

    return {
        "hoje": vencendo,
        "de_erro": por_estado.get("aprendendo", 0),
        "novas": por_estado.get("nova", 0),
        "adiadas": int(adiadas),
        "dominadas": int(dominadas),
        "total": int(total),
        "pausadas": int(pausadas),
        "respondidas_hoje": int(respondidas_hoje),
    }


async def modulos(session: AsyncSession) -> list[dict]:
    """Módulos, tópicos e o quanto de cada um vence quando.

    Uma consulta agregada por tópico e a montagem em memória. Com dez módulos e
    setenta tópicos, ir ao banco por tópico seria setenta round-trips para
    desenhar uma tela.

    Os contadores são do que está **em estudo**: banca pausada sai de `questoes`,
    `hoje`, `dominadas` e `com_erro`, e reaparece sozinha em `pausadas`. Um
    tópico que ficou só com questão de banca pausada mostra "0 · 27 pausadas" —
    que é a verdade, e é diferente de "tópico vazio".
    """
    h = hoje()
    # Uma vez só: o predicado entra em cinco agregados da mesma consulta.
    ativa = _em_estudo()
    mods = list(
        (
            await session.scalars(
                select(Modulo).order_by(Modulo.ordem, Modulo.nome)
            )
        ).unique().all()
    )

    linhas = (
        await session.execute(
            select(
                Topico.id,
                func.count(Questao.id).filter(ativa),
                func.count(Questao.id).filter(ativa, Agenda.proxima_em <= h),
                func.count(Questao.id).filter(ativa, Agenda.estado == "dominada"),
                func.count(Questao.id).filter(ativa, Agenda.total_erros > 0),
                func.min(Agenda.proxima_em).filter(ativa),
                func.count(Questao.id).filter(_pausada()),
                # Feita = respondida ao menos uma vez, certo ou errado.
                func.count(Questao.id).filter(
                    ativa, Questao.id.in_(select(Tentativa.questao_id))
                ),
            )
            .select_from(Topico)
            .outerjoin(Questao, Questao.topico_id == Topico.id)
            .outerjoin(Agenda, Agenda.questao_id == Questao.id)
            .group_by(Topico.id)
        )
    ).all()
    por_topico = {
        tid: {
            "questoes": n,
            "hoje": venc,
            "dominadas": dom,
            "com_erro": erradas,
            "proxima_em": prox,
            "pausadas": paradas,
            "feitas": feitas,
        }
        for tid, n, venc, dom, erradas, prox, paradas, feitas in linhas
    }

    saida = []
    for m in mods:
        topicos = []
        for t in sorted(m.topicos, key=lambda t: (t.ordem, t.nome)):
            d = por_topico.get(t.id, {})
            sub = edital.subtopico(m.nome, t.nome)
            materia = edital.POR_MODULO.get(m.nome)
            topicos.append(
                {
                    "id": str(t.id),
                    "nome": t.nome,
                    # O tópico do edital a que este subtópico pertence.
                    "pai": sub.pai if sub else None,
                    "edital": materia.edital_de(t.nome) if sub and materia else None,
                    "questoes": d.get("questoes", 0),
                    "feitas": d.get("feitas", 0),
                    "hoje": d.get("hoje", 0),
                    "dominadas": d.get("dominadas", 0),
                    "com_erro": d.get("com_erro", 0),
                    "proxima_em": d.get("proxima_em"),
                    "pausadas": d.get("pausadas", 0),
                    "ativo": t.ativo,
                }
            )
        proximas = [t["proxima_em"] for t in topicos if t["proxima_em"]]
        saida.append(
            {
                "id": str(m.id),
                "nome": m.nome,
                "trilha": m.trilha,
                "questoes": sum(t["questoes"] for t in topicos),
                "hoje": sum(t["hoje"] for t in topicos),
                "dominadas": sum(t["dominadas"] for t in topicos),
                "com_erro": sum(t["com_erro"] for t in topicos),
                "pausadas": sum(t["pausadas"] for t in topicos),
                "proxima_em": min(proximas) if proximas else None,
                "topicos": topicos,
            }
        )
    return saida
