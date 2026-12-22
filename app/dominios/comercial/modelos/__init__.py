"""Os modelos do motor comercial: a base de prospecção (D9) e o CRM (Fase 1)."""
from app.dominios.comercial.modelos.crm import Contato, Empresa, Interacao, Lead, Tarefa, Transicao
from app.dominios.comercial.modelos.prospeccao import (
    Atividade,
    Canal,
    Estabelecimento,
    Fonte,
    Identificador,
    Importacao,
    Origem,
    Supressao,
)

__all__ = [
    "Atividade",
    "Canal",
    "Contato",
    "Empresa",
    "Estabelecimento",
    "Fonte",
    "Identificador",
    "Importacao",
    "Interacao",
    "Lead",
    "Origem",
    "Supressao",
    "Tarefa",
    "Transicao",
]
