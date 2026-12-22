"""tira a base de conhecimento (RAG) e as pendências

O índice `conhecimento_chunk` (busca e pergunta às notas, embedding bge-m3 no
Ollama) e o quadro de `pendencia` saíram do Copiloto. O Transcrever continua:
grava a nota no vault, só não indexa mais.

Revision ID: 0023_sem_conhecimento
Revises: 0022_sem_fila
Create Date: 2026-12-22
"""
from __future__ import annotations

import pgvector.sqlalchemy
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0023_sem_conhecimento"
down_revision: str | None = "0022_sem_fila"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_table("conhecimento_chunk")
    op.drop_table("pendencia")


def downgrade() -> None:
    # Voltam vazias: o índice se refazia das notas; as pendências não voltam.
    op.create_table(
        "conhecimento_chunk",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("fonte_tipo", sa.String(length=30), nullable=False),
        sa.Column("fonte_ref", sa.Text(), nullable=False),
        sa.Column("fonte_hash", sa.String(length=64), nullable=False),
        sa.Column("ordem", sa.Integer(), nullable=False),
        sa.Column("titulo", sa.Text(), nullable=True),
        sa.Column("conteudo", sa.Text(), nullable=False),
        sa.Column("embedding", pgvector.sqlalchemy.Vector(dim=1024), nullable=True),
        sa.Column(
            "tsv",
            postgresql.TSVECTOR(),
            sa.Computed(
                "to_tsvector('portuguese', coalesce(titulo,'') || ' ' || conteudo)",
                persisted=True,
            ),
            nullable=True,
        ),
        sa.Column("metadados", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "atualizado_em",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_conhecimento_chunk_embedding",
        "conhecimento_chunk",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_with={"m": 16, "ef_construction": 64},
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.create_index(
        "ix_conhecimento_chunk_tsv", "conhecimento_chunk", ["tsv"], postgresql_using="gin"
    )
    op.create_index(
        "uq_conhecimento_chunk_fonte_ordem",
        "conhecimento_chunk",
        ["fonte_tipo", "fonte_ref", "ordem"],
        unique=True,
    )
    op.create_index("ix_conhecimento_chunk_fonte_hash", "conhecimento_chunk", ["fonte_hash"])
    op.create_index("ix_conhecimento_chunk_fonte_tipo", "conhecimento_chunk", ["fonte_tipo"])
    op.create_table(
        "pendencia",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("titulo", sa.Text(), nullable=False),
        sa.Column("descricao", sa.Text(), nullable=True),
        sa.Column("topico", sa.String(length=80), nullable=False),
        sa.Column("quando", sa.String(length=160), nullable=True),
        sa.Column("prazo", sa.Date(), nullable=True),
        sa.Column("onde", sa.Text(), nullable=True),
        sa.Column("coluna", sa.String(length=20), server_default="a_fazer", nullable=False),
        sa.Column("ordem", sa.Integer(), server_default="0", nullable=False),
        sa.Column("concluida_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "coluna IN ('a_fazer', 'fazendo', 'feito')", name="ck_pendencia_coluna"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_pendencia_coluna_ordem", "pendencia", ["coluna", "ordem"])
    op.create_index("ix_pendencia_topico", "pendencia", ["topico"])
