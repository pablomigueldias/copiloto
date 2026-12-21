"""Schemas da nota do perfil — /api/linkedin/*."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator


class PerfilLinkedinRequest(BaseModel):
    """O que eu colo e o que eu marco. Nada disto é gravado."""

    titulo: str = Field(default="", max_length=500)
    sobre: str = Field(default="", max_length=5_000)
    cargo_atual: str = Field(default="", max_length=5_000)
    historico: str = Field(default="", max_length=10_000)
    foco: Literal["vaga", "cliente"] = "vaga"

    destaques: int = Field(default=0, ge=0, le=100)
    recomendacoes: int = Field(default=0, ge=0, le=1000)
    ativo: bool = False
    banner: bool = False
    foto: bool = False
    competencias: bool = False
    contato: bool = False

    @model_validator(mode="after")
    def _tem_o_que_ler(self) -> PerfilLinkedinRequest:
        if len((self.titulo + self.sobre + self.cargo_atual).strip()) < 20:
            raise ValueError("cole pelo menos o título ou o sobre")
        return self


class NotaItem(BaseModel):
    id: str
    rotulo: str
    pontos: int
    maximo: int
    motivo: str


class Reescrita(BaseModel):
    campo: str
    rotulo: str
    texto: str
    avisos: list[str] = []
    faltas: int = 0


class AvaliacaoResponse(BaseModel):
    total: int
    notas: list[NotaItem]
    reescritas: list[Reescrita]
    usou_perfil_mestre: bool
