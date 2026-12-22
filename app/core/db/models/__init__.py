"""Registro dos modelos.

Importar este módulo popula ``Base.metadata`` — é o que o Alembic (e o teste
``test_db_schema``) usa para saber quais tabelas devem existir. Todo modelo
novo precisa aparecer aqui, senão some do autogenerate.
"""
from app.core.db.models.agente_evento import AgenteEvento
from app.core.db.models.ai_call import AiCall
from app.core.db.models.auth import Sessao, TentativaLogin, Usuario
from app.core.db.models.blog import BlogPost, BlogPostVersao
from app.core.db.models.comercial import (
    Atividade,
    Canal,
    Estabelecimento,
    Fonte,
    Identificador,
    Importacao,
    Origem,
    Supressao,
)
from app.core.db.models.estudo import (
    Agenda,
    Modulo,
    Questao,
    Reforco,
    ReforcoItem,
    Simulado,
    SimuladoItem,
    Tentativa,
    Topico,
)
from app.core.db.models.pessoal import (
    CandidaturaEmail,
    CandidaturaEvento,
    CandidaturaMensagem,
    PerfilMestre,
    Vaga,
)
from app.core.db.models.pipeline_event import PipelineEvent

__all__ = [
    "Agenda",
    "AgenteEvento",
    "AiCall",
    "Atividade",
    "BlogPost",
    "BlogPostVersao",
    "CandidaturaEmail",
    "CandidaturaEvento",
    "CandidaturaMensagem",
    "Canal",
    "Estabelecimento",
    "Fonte",
    "Identificador",
    "Importacao",
    "Modulo",
    "Origem",
    "PerfilMestre",
    "PipelineEvent",
    "Questao",
    "Reforco",
    "ReforcoItem",
    "Simulado",
    "SimuladoItem",
    "Sessao",
    "Supressao",
    "Tentativa",
    "TentativaLogin",
    "Topico",
    "Usuario",
    "Vaga",
]
