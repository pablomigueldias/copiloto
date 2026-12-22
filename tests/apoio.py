"""Ajuda para testar serviço que recebe a sessão do banco."""
from __future__ import annotations

from app.core.db.session import get_session


async def na_sessao(servico, *args, **kwargs):
    """Chama o serviço numa sessão só dele, como a rota faz a cada requisição."""
    async with get_session() as session:
        return await servico(session, *args, **kwargs)
