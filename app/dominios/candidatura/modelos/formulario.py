"""O que o preenchimento de formulários aprendeu, e as plataformas a manter em dia."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class FormularioCampo(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Nesta plataforma, este rótulo pede este dado. Guarda a chave, nunca o valor."""

    __tablename__ = "formulario_campo"

    plataforma: Mapped[str] = mapped_column(String(200), nullable=False)
    rotulo: Mapped[str] = mapped_column(String(300), nullable=False)  # normalizado
    chave: Mapped[str] = mapped_column(String(40), nullable=False)

    __table_args__ = (UniqueConstraint("plataforma", "rotulo", name="uq_formulario_campo"),)


class FormularioResposta(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Uma pergunta que eu já respondi. Vale em qualquer plataforma."""

    __tablename__ = "formulario_resposta"

    pergunta: Mapped[str] = mapped_column(String(300), nullable=False, unique=True)  # normalizada
    resposta: Mapped[str] = mapped_column(Text, nullable=False)


class PlataformaEmprego(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Um site onde tenho cadastro e que precisa acompanhar o meu perfil."""

    __tablename__ = "plataforma_emprego"

    nome: Mapped[str] = mapped_column(String(200), nullable=False)
    link: Mapped[str] = mapped_column(String(800), nullable=False, unique=True)
    atualizada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
