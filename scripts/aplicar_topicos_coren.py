"""Põe cada questão do COREN-SP no subtópico de `data/estudo/topicos-coren.json`.

    .venv/bin/python scripts/aplicar_topicos_coren.py

Idempotente. Muda só onde a questão mora: tentativas e agendamento seguem com
ela. Os itens de simulados já feitos são renomeados junto, para o desempenho
semanal continuar no mesmo subtópico. O tópico amplo que ficar vazio sai.
"""
from __future__ import annotations

import asyncio
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, select, update  # noqa: E402

from app.core.db.session import dispose_engine, get_session  # noqa: E402
from app.dominios.estudo import edital_coren as edital  # noqa: E402
from app.dominios.estudo.modelos.questao import Modulo, Questao, Topico  # noqa: E402
from app.dominios.estudo.modelos.simulado_edital import (  # noqa: E402
    GeracaoInedita,
    SimuladoEditalItem,
)


async def aplicar() -> tuple[int, int]:
    """(questões movidas, tópicos amplos removidos)."""
    movidas = removidos = 0
    async with get_session() as s:
        modulos = (await s.scalars(
            select(Modulo).where(Modulo.nome.in_(list(edital.POR_MODULO))))).unique().all()
        for m in modulos:
            topicos = {t.nome: t for t in m.topicos}
            destinos: dict = defaultdict(Counter)  # tópico antigo → para onde foram
            questoes = (await s.scalars(select(Questao).where(
                Questao.topico_id.in_([t.id for t in m.topicos])))).unique().all()
            for q in questoes:
                sub = edital.subtopico_da_origem(m.nome, q.origem or "")
                if sub is None:
                    continue
                alvo = topicos.get(sub.nome)
                if alvo is None:
                    alvo = Topico(modulo_id=m.id, nome=sub.nome)
                    s.add(alvo)
                    await s.flush()
                    topicos[sub.nome] = alvo
                alvo.ordem = sub.ordem
                if q.topico_id != alvo.id:
                    destinos[q.topico_id][alvo.id] += 1
                    q.topico_id = alvo.id
                    movidas += 1
                await s.execute(update(SimuladoEditalItem)
                                .where(SimuladoEditalItem.questao_id == q.id)
                                .values(topico_id=alvo.id, topico=alvo.nome))
            await s.flush()
            for antigo, para in destinos.items():
                if await s.scalar(select(func.count()).select_from(Questao)
                                  .where(Questao.topico_id == antigo)):
                    continue
                # O registro da geração cairia em cascata com o tópico.
                await s.execute(update(GeracaoInedita).where(GeracaoInedita.topico_id == antigo)
                                .values(topico_id=para.most_common(1)[0][0]))
                await s.delete(await s.get(Topico, antigo))
                removidos += 1
        await s.commit()
    return movidas, removidos


async def main() -> None:
    try:
        movidas, removidos = await aplicar()
    finally:
        await dispose_engine()
    print(f"{movidas} questões movidas, {removidos} tópicos amplos removidos.")


if __name__ == "__main__":
    asyncio.run(main())
