"""Rota da nota do perfil do LinkedIn — /api/linkedin/*.

Texto colado entra, nota e reescrita saem. Não abre o LinkedIn e não grava.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.core.auth.dependencia import usuario_atual
from app.core.db.models.auth.usuario import Usuario
from app.core.llm.tipos import LLMErro
from app.dominios.candidatura import linkedin
from app.dominios.candidatura.schemas_linkedin import AvaliacaoResponse, PerfilLinkedinRequest

UsuarioLogado = Annotated[Usuario, Depends(usuario_atual)]

router = APIRouter(prefix="/api/linkedin", tags=["candidatura"])


@router.post("/perfil", response_model=AvaliacaoResponse, summary="Nota e reescrita do perfil")
async def post_perfil(req: PerfilLinkedinRequest, _: UsuarioLogado) -> AvaliacaoResponse:
    textos = {"titulo", "sobre", "cargo_atual", "historico", "foco"}
    try:
        r = await linkedin.avaliar(
            linkedin.Colado(**req.model_dump(include=textos)), req.model_dump(exclude=textos)
        )
    except LLMErro as e:
        raise HTTPException(status_code=502, detail=f"o Claude não respondeu: {e}") from e
    return AvaliacaoResponse(**r)
