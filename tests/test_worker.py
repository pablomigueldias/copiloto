"""O worker — sem Redis no ar.

Job neste projeto é função fina que chama serviço, então o que se testa aqui é
justamente isso: que o job chama o serviço certo, mede, e não enche a
observabilidade de "nada aconteceu". O `arq` em si não é testado — é biblioteca.
"""
from __future__ import annotations

from app.core.db.session import get_session, na_sessao
from app.worker import jobs
from app.worker.main import WorkerSettings

# ── Cron ──────────────────────────────────────────────────────────


def test_worker_registra_os_jobs():
    nomes = {f.__name__ for f in WorkerSettings.functions}
    assert nomes == {
        "bater_ponto", "marcar_followup", "ler_emails",
        "cadastrar_certificados",
    }
    # A GPU é uma só: o worker nunca roda dois jobs ao mesmo tempo.
    assert WorkerSettings.max_jobs == 1


async def test_bater_ponto_marca_o_worker_como_vivo(monkeypatch):
    """O batimento que o painel lê. Ver app/worker/vida.py."""
    marcados: list[str] = []

    async def falso(quando: str) -> None:
        marcados.append(quando)

    monkeypatch.setattr(jobs.vida, "marcar_vivo", falso)
    quando = await jobs.bater_ponto({})
    assert marcados == [quando]


async def test_marcar_followup_pega_candidatura_esquecida():
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update

    from app.dominios.candidatura import vagas
    from app.dominios.candidatura.modelos.candidatura_evento import CandidaturaEvento

    v = await na_sessao(vagas.criar, descricao="Vaga de dados com Python e SQL. " * 3)
    await na_sessao(vagas.registrar_evento, v.id, "enviada")
    async with get_session() as s:
        await s.execute(
            update(CandidaturaEvento)
            .where(CandidaturaEvento.vaga_id == v.id)
            .values(ocorreu_em=datetime.now(UTC) - timedelta(days=10))
        )
        await s.commit()

    assert await jobs.marcar_followup({}) == 1
    # Roda todo dia: marcar de novo encheria o histórico de ruído.
    assert await jobs.marcar_followup({}) == 0
