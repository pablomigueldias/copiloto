"""candidatura — as respostas das empresas, e o envio que faltava no histórico

Trocar o status pela tela não gravava o evento `enviada`, e sem ele não há de
onde contar os dias do follow-up. Aqui entra o evento das vagas que já estavam
nesse caso, com a data da última edição.

Revision ID: 0020_candidatura_mensagem
Revises: 0019_simulado_edital
Create Date: 2026-12-20
"""
from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0020_candidatura_mensagem"
down_revision: str | None = "0019_simulado_edital"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "candidatura_mensagem",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("vaga_id", UUID, sa.ForeignKey("pessoal_vagas.id", ondelete="CASCADE")),
        sa.Column("canal", sa.String(20), nullable=False),
        sa.Column("ref", sa.String(500), unique=True),
        sa.Column("remetente", sa.String(300)),
        sa.Column("assunto", sa.String(500)),
        sa.Column("texto", sa.Text(), nullable=False),
        sa.Column("recebida_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tipo", sa.String(20)),
        sa.Column("resumo", sa.Text()),
        sa.Column("proximo_passo", sa.Text()),
        sa.Column("prazo", sa.DateTime(timezone=True)),
        sa.Column("status_anterior", sa.String(30)),
        sa.Column("evento_id", UUID),
        sa.Column("ignorada", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_candidatura_mensagem_vaga", "candidatura_mensagem", ["vaga_id", "recebida_em"])
    op.execute("""
        INSERT INTO candidatura_evento (vaga_id, evento, detalhe, ocorreu_em)
        SELECT v.id, 'enviada', NULL, COALESCE(
            (SELECT max(e.ocorreu_em) FROM candidatura_evento e
              WHERE e.vaga_id = v.id AND e.evento = 'editada' AND e.detalhe LIKE '%status%'),
            v.updated_at)
        FROM pessoal_vagas v
        WHERE v.status IN ('candidatei', 'respondeu', 'entrevista')
          AND NOT EXISTS (SELECT 1 FROM candidatura_evento e
                           WHERE e.vaga_id = v.id AND e.evento = 'enviada')
    """)


def downgrade() -> None:
    op.drop_table("candidatura_mensagem")
