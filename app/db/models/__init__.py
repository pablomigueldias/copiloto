"""Registro dos modelos.

Importar este módulo popula ``Base.metadata`` — é o que o Alembic (e o teste
``test_db_schema``) usa para saber quais tabelas devem existir. Todo modelo
novo precisa aparecer aqui, senão some do autogenerate.
"""
from app.db.models.acao_pendente import AcaoPendente
from app.db.models.agente_evento import AgenteEvento
from app.db.models.ai_call import AiCall
from app.db.models.auth import Sessao, TentativaLogin, Usuario
from app.db.models.blog import BlogPost, BlogPostVersao
from app.db.models.comercial import (
    Atividade,
    Canal,
    Estabelecimento,
    Fonte,
    Identificador,
    Importacao,
    Origem,
    Supressao,
)
from app.db.models.conhecimento import ConhecimentoChunk
from app.db.models.estudo import (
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
from app.db.models.exemplo_estilo import ExemploEstilo
from app.db.models.pendencia import Pendencia
from app.db.models.pessoal import (
    CandidaturaEmail,
    CandidaturaEvento,
    CandidaturaMensagem,
    PerfilMestre,
    Vaga,
)
from app.db.models.pipeline_event import PipelineEvent

__all__ = [
    "AcaoPendente",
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
    "ConhecimentoChunk",
    "Estabelecimento",
    "ExemploEstilo",
    "Fonte",
    "Identificador",
    "Importacao",
    "Modulo",
    "Origem",
    "Pendencia",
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
