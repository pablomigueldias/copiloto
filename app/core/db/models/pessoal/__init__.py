from app.core.db.models.pessoal.candidatura_email import CandidaturaEmail
from app.core.db.models.pessoal.candidatura_evento import EVENTOS, CandidaturaEvento
from app.core.db.models.pessoal.candidatura_mensagem import CandidaturaMensagem
from app.core.db.models.pessoal.perfil_mestre import PerfilMestre
from app.core.db.models.pessoal.vaga import STATUS_VAGA, Vaga

__all__ = [
    "EVENTOS",
    "STATUS_VAGA",
    "CandidaturaEmail",
    "CandidaturaEvento",
    "CandidaturaMensagem",
    "PerfilMestre",
    "Vaga",
]
