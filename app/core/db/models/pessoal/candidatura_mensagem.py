"""O que a empresa respondeu: e-mail lido da caixa ou WhatsApp colado."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, Text, func, text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db.base import Base, UUIDPrimaryKeyMixin


class CandidaturaMensagem(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "candidatura_mensagem"

    # Nulo = parece de processo seletivo, mas não deu para saber de qual vaga.
    vaga_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("pessoal_vagas.id", ondelete="CASCADE")
    )
    canal: Mapped[str] = mapped_column(String(20), nullable=False)  # email | whatsapp
    # O Message-ID: ler a caixa duas vezes não pode mover a vaga duas vezes.
    ref: Mapped[str | None] = mapped_column(String(500), unique=True)
    remetente: Mapped[str | None] = mapped_column(String(300))
    assunto: Mapped[str | None] = mapped_column(String(500))
    texto: Mapped[str] = mapped_column(Text, nullable=False)
    recebida_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    tipo: Mapped[str | None] = mapped_column(String(20))
    resumo: Mapped[str | None] = mapped_column(Text)
    proximo_passo: Mapped[str | None] = mapped_column(Text)
    prazo: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # O que ela mudou na vaga, para dar para desfazer.
    status_anterior: Mapped[str | None] = mapped_column(String(30))
    evento_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    ignorada: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (Index("ix_candidatura_mensagem_vaga", "vaga_id", "recebida_em"),)
