"""Os modelos do núcleo. Os de cada domínio moram com ele; quem junta tudo para o
Alembic é ``app/modelos.py``.
"""
from app.core.db.models.agente_evento import AgenteEvento
from app.core.db.models.ai_call import AiCall
from app.core.db.models.auth import Sessao, TentativaLogin, Usuario
from app.core.db.models.pipeline_event import PipelineEvent

__all__ = ["AgenteEvento", "AiCall", "PipelineEvent", "Sessao", "TentativaLogin", "Usuario"]
