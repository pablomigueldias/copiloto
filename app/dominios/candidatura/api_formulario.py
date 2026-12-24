"""Rotas do preenchimento de formulários — /api/formulario/* e /api/plataformas/*."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencia import usuario_atual
from app.core.db.models.auth.usuario import Usuario
from app.core.db.session import Sessao, na_sessao
from app.core.llm.tipos import LLMErro
from app.dominios.candidatura import perfil, vagas
from app.dominios.candidatura.modelos import PerfilMestre, PlataformaEmprego, Vaga
from app.dominios.candidatura.preenchimento import formulario, navegador

UsuarioLogado = Annotated[Usuario, Depends(usuario_atual)]

router = APIRouter(prefix="/api", tags=["candidatura"])


class AbrirRequest(BaseModel):
    vaga_id: UUID | None = None
    plataforma_id: UUID | None = None
    # A metade direita da tela, em pixels: quem sabe o tamanho é o painel.
    largura: int = Field(default=640, ge=300, le=4000)
    altura: int = Field(default=700, ge=300, le=4000)


class RespostaRequest(BaseModel):
    campo: str = Field(max_length=40)
    valor: str = Field(min_length=1, max_length=5000)
    guardar: bool = False


class CampoRequest(BaseModel):
    campo: str = Field(max_length=40)


class CadastrarRequest(BaseModel):
    tipo: Literal["curso", "exp", "form"]


class PausaRequest(BaseModel):
    pausado: bool


class LiberarRequest(BaseModel):
    site: str = Field(max_length=200)


class PlataformaRequest(BaseModel):
    nome: str = Field(min_length=1, max_length=200)
    link: str = Field(max_length=800)


class CampoLido(BaseModel):
    id: str
    rotulo: str
    tipo: str
    opcoes: list[str]
    obrigatorio: bool
    atual: str
    chave: str
    valor: str
    situacao: str
    origem: str
    avisos: list[str] = []


class EstadoResponse(BaseModel):
    aberto: bool
    fase: str
    aviso: str = ""
    url: str = ""
    pedir_site: str = ""
    pausado: bool = False
    escrevendo: bool = False
    adicionar: dict[str, int] = {}
    vaga_id: str | None = None
    plataforma_id: str | None = None
    campos: list[CampoLido] = []


class RascunhoResponse(BaseModel):
    texto: str
    avisos: list[str]


class PlataformaResponse(BaseModel):
    id: str
    nome: str
    link: str
    atualizada_em: datetime | None
    desatualizada: bool


class ArquivoResponse(BaseModel):
    valor: str
    nome: str


def _conflito(e: Exception) -> HTTPException:
    return HTTPException(status_code=409, detail=str(e))


@router.get("/formulario", response_model=EstadoResponse, summary="A janela e os campos lidos")
async def get_estado(_: UsuarioLogado) -> EstadoResponse:
    return EstadoResponse(**navegador.estado())


@router.post("/formulario/abrir", response_model=EstadoResponse, summary="Abre a vaga na janela")
async def post_abrir(req: AbrirRequest, _: UsuarioLogado) -> EstadoResponse:
    tamanho = (req.largura, req.altura)
    try:
        if req.vaga_id:
            v = await na_sessao(vagas.obter, req.vaga_id)
            await navegador.abrir(v.link, vaga_id=str(v.id), tamanho=tamanho)
        elif req.plataforma_id:
            p = await na_sessao(_plataforma, req.plataforma_id)
            await navegador.abrir(p.link, plataforma_id=str(p.id), tamanho=tamanho)
        else:
            raise HTTPException(status_code=422, detail="Diga qual vaga ou plataforma abrir.")
    except vagas.VagaNaoEncontrada as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except (navegador.NavegadorErro, perfil.PerfilAusente) as e:
        raise _conflito(e) from e
    return EstadoResponse(**navegador.estado())


@router.post("/formulario/responder", response_model=EstadoResponse, summary="Preenche um campo")
async def post_responder(req: RespostaRequest, _: UsuarioLogado) -> EstadoResponse:
    try:
        await navegador.responder(req.campo, req.valor.strip(), guardar=req.guardar)
    except navegador.NavegadorErro as e:
        raise _conflito(e) from e
    return EstadoResponse(**navegador.estado())


@router.post("/formulario/rascunho", response_model=RascunhoResponse, summary="Rascunha a resposta")
async def post_rascunho(req: CampoRequest, _: UsuarioLogado) -> RascunhoResponse:
    try:
        texto, avisos = await navegador.rascunho(req.campo)
    except navegador.NavegadorErro as e:
        raise _conflito(e) from e
    except LLMErro as e:
        raise HTTPException(status_code=502, detail=f"o Claude não respondeu: {e}") from e
    return RascunhoResponse(texto=texto, avisos=avisos)


@router.post("/formulario/cadastrar", response_model=EstadoResponse,
             summary="Cadastra todos os cursos, experiências ou formações que faltam")
async def post_cadastrar(req: CadastrarRequest, _: UsuarioLogado) -> EstadoResponse:
    try:
        navegador.cadastrar_todos(req.tipo)
    except navegador.NavegadorErro as e:
        raise _conflito(e) from e
    return EstadoResponse(**navegador.estado())


@router.post("/formulario/pausa", response_model=EstadoResponse, summary="Pausa ou continua")
async def post_pausa(req: PausaRequest, _: UsuarioLogado) -> EstadoResponse:
    try:
        navegador.pausar(req.pausado)
    except navegador.NavegadorErro as e:
        raise _conflito(e) from e
    return EstadoResponse(**navegador.estado())


@router.post("/formulario/liberar", response_model=EstadoResponse, summary="Libera outro site")
async def post_liberar(req: LiberarRequest, _: UsuarioLogado) -> EstadoResponse:
    try:
        navegador.liberar(req.site)
    except navegador.NavegadorErro as e:
        raise _conflito(e) from e
    return EstadoResponse(**navegador.estado())


@router.post("/formulario/estrutura", status_code=204, response_model=None,
             summary="Guarda a página que não foi bem lida")
async def post_estrutura(_: UsuarioLogado) -> None:
    try:
        await navegador.guardar_estrutura()
    except navegador.NavegadorErro as e:
        raise _conflito(e) from e


@router.post("/formulario/fechar", response_model=EstadoResponse, summary="Fecha a janela")
async def post_fechar(_: UsuarioLogado) -> EstadoResponse:
    await navegador.fechar()
    return EstadoResponse(**navegador.estado())


@router.get("/formulario/arquivos", response_model=list[ArquivoResponse], summary="O que dá para anexar")
async def get_arquivos(_: UsuarioLogado, session: Sessao) -> list[ArquivoResponse]:
    linhas = await session.execute(
        select(Vaga.id, Vaga.titulo, Vaga.empresa)
        .where(Vaga.curriculo_json.is_not(None))
        .order_by(Vaga.curriculo_gerado_em.desc().nulls_last())
    )
    curriculos = [
        ArquivoResponse(valor=str(i), nome=f"Currículo: {t}" + (f" ({e})" if e else ""))
        for i, t, e in linhas
    ]
    if formulario.FOTO.is_file():
        curriculos.append(ArquivoResponse(valor="foto", nome="Minha foto"))
    try:
        fatos = await perfil.carregar(session)
    except perfil.PerfilAusente:
        return curriculos
    return curriculos + [
        ArquivoResponse(valor=f"certificado:{c['nome']}", nome=f"Certificado: {c['nome']}")
        for c in fatos.certificacoes
        if c.get("nome") and perfil.arquivo_do_certificado(fatos, c["nome"])
    ]


async def _plataforma(session: AsyncSession, id_: UUID) -> PlataformaEmprego:
    p = await session.get(PlataformaEmprego, id_)
    if p is None:
        raise HTTPException(status_code=404, detail="Esta plataforma não existe.")
    return p


@router.get("/plataformas", response_model=list[PlataformaResponse], summary="Onde tenho cadastro")
async def get_plataformas(_: UsuarioLogado, session: Sessao) -> list[PlataformaResponse]:
    mudou = await session.scalar(
        select(func.max(PerfilMestre.updated_at)).where(PerfilMestre.ativo.is_(True))
    )
    todas = await session.scalars(select(PlataformaEmprego).order_by(PlataformaEmprego.nome))
    return [
        PlataformaResponse(
            id=str(p.id), nome=p.nome, link=p.link, atualizada_em=p.atualizada_em,
            desatualizada=p.atualizada_em is None or bool(mudou and mudou > p.atualizada_em),
        )
        for p in todas
    ]


@router.post("/plataformas", status_code=201, response_model=PlataformaResponse, summary="Guarda um link")
async def post_plataforma(req: PlataformaRequest, _: UsuarioLogado, session: Sessao) -> PlataformaResponse:
    try:
        p = PlataformaEmprego(nome=req.nome.strip(), link=navegador.validar_link(req.link.strip()))
        session.add(p)
        await session.commit()
    except navegador.NavegadorErro as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except IntegrityError as e:
        raise HTTPException(status_code=409, detail="Este link já está na lista.") from e
    return PlataformaResponse(
        id=str(p.id), nome=p.nome, link=p.link, atualizada_em=None, desatualizada=True
    )


@router.post("/plataformas/{id_}/atualizada", status_code=204, response_model=None, summary="Marca como em dia")
async def post_atualizada(id_: UUID, _: UsuarioLogado, session: Sessao) -> None:
    (await _plataforma(session, id_)).atualizada_em = datetime.now(UTC)
    await session.commit()


@router.delete("/plataformas/{id_}", status_code=204, response_model=None, summary="Tira da lista")
async def delete_plataforma(id_: UUID, _: UsuarioLogado, session: Sessao) -> None:
    await session.delete(await _plataforma(session, id_))
    await session.commit()
