"""Rotas do simulado do edital (COREN-SP 2026) — /api/estudo/simulado-edital/*.

Durante a prova o gabarito não sai do servidor: `GET /{id}` de um simulado em
andamento devolve o item sem gabarito, sem explicação e sem o tópico. Depois de
entregue, a mesma rota devolve tudo.
"""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.auth.dependencia import usuario_atual
from app.core.db.models.auth.usuario import Usuario
from app.core.db.session import Sessao
from app.dominios.estudo import simulado_edital as servico
from app.dominios.estudo.servico import EstudoErro

UsuarioLogado = Annotated[Usuario, Depends(usuario_atual)]

router = APIRouter(prefix="/api/estudo/simulado-edital", tags=["simulado-edital"])


class MarcarRequest(BaseModel):
    # `null` deixa em branco: vale 0, em vez de −1 do erro.
    resposta: str | None = Field(default=None, pattern="^[CE]$")


class GerarRequest(BaseModel):
    topicos: list[UUID] = Field(min_length=1)


def _http(e: EstudoErro) -> HTTPException:
    if isinstance(e, servico.SimuladoNaoEncontrado):
        return HTTPException(status_code=404, detail=str(e))
    if isinstance(e, servico.EstadoInvalido):
        return HTTPException(status_code=409, detail=str(e))
    return HTTPException(status_code=422, detail=str(e))


@router.get("", summary="O próximo simulado, o andamento, o histórico e o desempenho")
async def get_estado(_: UsuarioLogado, session: Sessao) -> dict:
    return await servico.estado(session)


@router.post("", status_code=201, summary="Monta o próximo simulado")
async def post_simulado(_: UsuarioLogado, session: Sessao) -> dict:
    try:
        sim = await servico.iniciar(session)
    except EstudoErro as e:
        raise _http(e) from e
    return await servico.obter(session, sim.id)


@router.get("/desempenho", summary="Desempenho semanal por tópico")
async def get_desempenho(_: UsuarioLogado, session: Sessao) -> dict:
    return await servico.desempenho_semanal(session)


@router.post("/ineditas", summary="Escreve questões inéditas para os tópicos")
async def post_ineditas(req: GerarRequest, _: UsuarioLogado, session: Sessao) -> dict:
    try:
        return {"topicos": await servico.gerar(session, req.topicos)}
    except EstudoErro as e:
        raise _http(e) from e


@router.get("/{simulado_id}", summary="O caderno — sem gabarito até entregar")
async def get_simulado(simulado_id: UUID, _: UsuarioLogado, session: Sessao) -> dict:
    try:
        return await servico.obter(session, simulado_id)
    except EstudoErro as e:
        raise _http(e) from e


@router.put("/{simulado_id}/{ordem}", summary="Marca C, E ou branco (sem corrigir)")
async def put_resposta(simulado_id: UUID, ordem: int, req: MarcarRequest,
                       _: UsuarioLogado, session: Sessao) -> dict:
    try:
        return await servico.marcar(session, simulado_id, ordem, req.resposta)
    except EstudoErro as e:
        raise _http(e) from e


@router.post("/{simulado_id}/entregar", summary="Entrega: nota líquida do edital")
async def post_entregar(simulado_id: UUID, _: UsuarioLogado, session: Sessao) -> dict:
    try:
        return await servico.finalizar(session, simulado_id)
    except EstudoErro as e:
        raise _http(e) from e


@router.get("/{simulado_id}/resultado", summary="Nota líquida por área, matéria e tópico")
async def get_resultado(simulado_id: UUID, _: UsuarioLogado, session: Sessao) -> dict:
    try:
        return await servico.resultado(session, simulado_id)
    except EstudoErro as e:
        raise _http(e) from e
