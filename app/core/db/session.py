"""Engine e sessão do Postgres.

Convenção da casa: serviço que só fala com o banco recebe a sessão como primeiro
parâmetro; na rota ela vem de ``Sessao``. Fluxo que espera LLM, rede ou git abre
sessões curtas (``async with get_session() as session: ...``) entre uma espera e
outra. Quem dá o ``commit`` é sempre o serviço.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings
from app.core.logger import get_logger

logger = get_logger()

engine: AsyncEngine = create_async_engine(
    settings.database_url,
    echo=settings.db_echo,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=10,
    pool_recycle=3600,
)

SessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


@asynccontextmanager
async def get_session() -> AsyncIterator[AsyncSession]:
    session = SessionLocal()
    try:
        yield session
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


async def na_sessao(servico, *args, **kwargs):
    """Chama um serviço numa sessão curta, só dele: `await na_sessao(vagas.obter, id)`.

    Para quem não é rota: worker, CLI e fluxo que espera o LLM entre duas leituras.
    """
    async with get_session() as session:
        return await servico(session, *args, **kwargs)


async def dispose_engine() -> None:
    logger.info("Fechando engine do Postgres...")
    await engine.dispose()


async def _sessao_da_rota() -> AsyncIterator[AsyncSession]:
    async with get_session() as session:
        yield session


# A sessão da requisição. Rota que espera o LLM não usa: a conexão ficaria presa
# durante a resposta. Ali o serviço abre sessões curtas com `get_session`.
Sessao = Annotated[AsyncSession, Depends(_sessao_da_rota)]
