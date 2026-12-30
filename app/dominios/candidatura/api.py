"""Rotas da candidatura — /api/vagas/*.

A entrada é sempre texto colado (zero automação de LinkedIn: o porquê está em `vagas.py`). O
que a API faz é o que a CLI faz — analisar, gerar, registrar evento e medir.

**Não existe rota de enviar.** O currículo vira PDF; o envio é por fora.
"""
from __future__ import annotations

from dataclasses import asdict
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response

from app.core.auth.dependencia import usuario_atual
from app.core.config import settings
from app.core.db.models.auth.usuario import Usuario
from app.core.db.session import Sessao, na_sessao
from app.core.llm.tipos import LLMErro
from app.dominios.candidatura import (
    acompanhamento,
    caixa,
    curriculo,
    demanda,
    perfil,
    salario,
    servico,
    vagas,
)
from app.dominios.candidatura import metricas as painel
from app.dominios.candidatura.modelos.vaga import STATUS_VAGA
from app.dominios.candidatura.schemas import (
    CurriculoTexto,
    CurriculoTextoResponse,
    DemandaResponse,
    EmailSituacao,
    EventoRequest,
    GeracaoResponse,
    MensagemRequest,
    MensagemResponse,
    MetricasResponse,
    PaginaVagas,
    Salario,
    VagaDetalheResponse,
    VagaLinha,
    VagaPatch,
    VagaRequest,
    VagaResponse,
    VincularRequest,
)

SEM_LEITURA = "O Claude não respondeu agora. A mensagem não foi registrada; tente de novo."

UsuarioLogado = Annotated[Usuario, Depends(usuario_atual)]

router = APIRouter(prefix="/api/vagas", tags=["candidatura"])


def _json(v) -> dict:
    return {**{c: getattr(v, c) for c in VagaResponse.model_fields if c != "id"}, "id": str(v.id)}


def _linha(v, proximo: dict | None = None) -> VagaLinha:
    """A vaga enxuta da listagem. Ver `VagaLinha` para o porquê."""
    return VagaLinha(
        **{
            c: getattr(v, c)
            for c in VagaLinha.model_fields
            if c not in ("id", "tem_curriculo", "proximo")
        },
        id=str(v.id),
        tem_curriculo=v.curriculo_json is not None,
        proximo=proximo,
    )


@router.post("", response_model=VagaResponse, status_code=201, summary="Cola uma vaga")
async def post_vaga(_: UsuarioLogado, session: Sessao, req: VagaRequest) -> VagaResponse:
    try:
        vaga = await vagas.criar(session, **req.model_dump())
    except vagas.VagaErro as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return VagaResponse(**_json(vaga))


@router.get("", response_model=PaginaVagas, summary="As vagas, mais aderentes primeiro")
async def get_vagas(
    _: UsuarioLogado,
    session: Sessao,
    status: str | None = None,
    limite: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginaVagas:
    if status and status not in STATUS_VAGA:
        raise HTTPException(status_code=422, detail=f"status inválido: {status}")
    total, itens = await vagas.listar(session, status=status, limite=limite, offset=offset)
    passos = await acompanhamento.passos(session, itens)
    return PaginaVagas(total=total, itens=[_linha(v, passos[v.id]) for v in itens])


@router.get("/metricas", response_model=MetricasResponse, summary="Funil e follow-up")
async def get_metricas(_: UsuarioLogado, session: Sessao) -> MetricasResponse:
    return MetricasResponse(**(await painel.calcular(session)).como_json())


@router.get("/demanda", response_model=DemandaResponse, summary="O que as vagas pedem")
async def get_demanda(_: UsuarioLogado, session: Sessao) -> DemandaResponse:
    return DemandaResponse(**asdict(await demanda.calcular(session)))


def _mensagem(m) -> MensagemResponse:
    campos = {c: getattr(m, c) for c in MensagemResponse.model_fields if c != "id"}
    return MensagemResponse(id=str(m.id), **campos)


@router.get("/email", response_model=EmailSituacao, summary="A caixa está conectada?")
async def get_email(_: UsuarioLogado) -> EmailSituacao:
    ligado = caixa.configurado()
    return EmailSituacao(
        configurado=ligado, usuario=settings.email_usuario if ligado else None
    )


@router.post("/email", response_model=EmailSituacao, summary="Lê os e-mails novos agora")
async def post_email(_: UsuarioLogado) -> EmailSituacao:
    try:
        novas = await caixa.verificar()
    except caixa.EmailErro as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    return EmailSituacao(
        configurado=caixa.configurado(), usuario=settings.email_usuario or None, novas=novas
    )


@router.get(
    "/mensagens", response_model=list[MensagemResponse], summary="Respostas sem vaga definida"
)
async def get_mensagens(_: UsuarioLogado, session: Sessao) -> list[MensagemResponse]:
    return [_mensagem(m) for m in await acompanhamento.sem_vaga(session)]


@router.post(
    "/mensagens/{mensagem_id}/vaga", status_code=204, response_model=None,
    response_class=Response, summary="Diz de qual vaga é a mensagem",
)
async def post_vincular(mensagem_id: UUID, req: VincularRequest, _: UsuarioLogado) -> None:
    try:
        await acompanhamento.vincular(mensagem_id, req.vaga_id)
    except (vagas.VagaNaoEncontrada, acompanhamento.MensagemNaoEncontrada) as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except vagas.VagaErro as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except LLMErro as e:
        raise HTTPException(status_code=503, detail=SEM_LEITURA) from e


@router.post(
    "/mensagens/{mensagem_id}/desfazer", status_code=204, response_model=None,
    response_class=Response, summary="Desfaz o que a mensagem mudou",
)
async def post_desfazer(mensagem_id: UUID, _: UsuarioLogado, session: Sessao) -> None:
    try:
        await acompanhamento.desfazer(session, mensagem_id)
    except acompanhamento.MensagemNaoEncontrada as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.post(
    "/{vaga_id}/mensagem", response_model=MensagemResponse, status_code=201,
    summary="Cola uma resposta da empresa",
)
async def post_mensagem(
    vaga_id: UUID, req: MensagemRequest, _: UsuarioLogado
) -> MensagemResponse:
    try:
        vaga = await na_sessao(vagas.obter, vaga_id)
        m = await acompanhamento.receber(vaga, req.texto, canal=req.canal)
    except vagas.VagaNaoEncontrada as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except LLMErro as e:
        raise HTTPException(status_code=503, detail=SEM_LEITURA) from e
    return _mensagem(m)


@router.get("/certificado", response_class=FileResponse, summary="Baixa um certificado meu")
async def get_certificado(nome: str, _: UsuarioLogado, session: Sessao) -> FileResponse:
    try:
        achado = perfil.arquivo_do_certificado(await perfil.carregar(session), nome)
    except perfil.PerfilAusente as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    if achado is None:
        raise HTTPException(status_code=404, detail="Não achei o arquivo deste certificado.")
    return FileResponse(achado[0], filename=achado[1])


@router.get("/{vaga_id}", response_model=VagaDetalheResponse, summary="Uma vaga, com histórico")
async def get_vaga(vaga_id: UUID, _: UsuarioLogado, session: Sessao) -> VagaDetalheResponse:
    try:
        vaga = await vagas.obter(session, vaga_id)
    except vagas.VagaNaoEncontrada as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    historico = await vagas.historico(session, vaga_id)
    mensagens = await acompanhamento.mensagens_da_vaga(session, vaga_id)
    try:
        fatos = await perfil.carregar(session)
        certificados = [
            {**c, "tem_arquivo": perfil.arquivo_do_certificado(fatos, c["nome"]) is not None}
            for c in curriculo.certificacoes_da_vaga(fatos, vaga.analise_json, vaga.titulo)
        ]
    except perfil.PerfilAusente:
        certificados = []
    return VagaDetalheResponse(
        **_json(vaga),
        descricao=vaga.descricao,
        historico=[
            {"evento": e.evento, "detalhe": e.detalhe, "ocorreu_em": e.ocorreu_em}
            for e in historico
        ],
        proximo=acompanhamento.proximo_passo(vaga, historico, mensagens),
        mensagens=[_mensagem(m) for m in mensagens],
        texto_followup=acompanhamento.texto_followup(vaga, historico),
        salario=vaga.salario_json,
        sites=caixa.sites_da_vaga(vaga),
        certificados=certificados,
    )


@router.post("/{vaga_id}/salario", response_model=Salario, summary="Pesquisa quanto pedir")
async def post_salario(vaga_id: UUID, _: UsuarioLogado) -> Salario:
    try:
        return Salario(**await salario.pesquisar(vaga_id))
    except vagas.VagaNaoEncontrada as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except salario.SemDados as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except LLMErro as e:
        raise HTTPException(
            status_code=503, detail="O Claude não conseguiu pesquisar agora. Tente de novo."
        ) from e


@router.patch("/{vaga_id}", response_model=VagaResponse, summary="Corrige campos da vaga")
async def patch_vaga(vaga_id: UUID, req: VagaPatch, _: UsuarioLogado, session: Sessao) -> VagaResponse:
    """Edição campo a campo, direto do painel.

    `exclude_unset` é o que separa "não mandei este campo" de "mandei vazio para
    limpar" — sem ele, salvar o título apagaria a empresa.
    """
    campos = req.model_dump(exclude_unset=True)
    if not campos:
        raise HTTPException(status_code=422, detail="Nada para atualizar.")
    try:
        vaga = await vagas.atualizar(session, vaga_id, campos)
    except vagas.VagaNaoEncontrada as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except vagas.VagaErro as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return VagaResponse(**_json(vaga))


@router.delete(
    "/{vaga_id}",
    status_code=204,
    # 204 não tem corpo, por definição. Sem `response_model=None` explícito
    # esta versão do FastAPI infere um modelo da anotação e recusa a rota no
    # import — quebrando a aplicação inteira, não só esta rota.
    response_model=None,
    response_class=Response,
    summary="Apaga a vaga e o histórico dela",
)
async def delete_vaga(vaga_id: UUID, _: UsuarioLogado, session: Sessao) -> None:
    """Remove a vaga e o histórico dela (`ON DELETE CASCADE`). Irreversível.

    Quem confirma é a tela, com o aviso de que os eventos vão junto.
    """
    try:
        await vagas.apagar(session, vaga_id)
    except vagas.VagaNaoEncontrada as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.post("/{vaga_id}/analisar", response_model=VagaResponse, summary="Requisitos + match")
async def post_analisar(vaga_id: UUID, _: UsuarioLogado, forcar: bool = False) -> VagaResponse:
    try:
        analise = await servico.analisar(vaga_id, forcar=forcar)
    except vagas.VagaNaoEncontrada as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except perfil.PerfilAusente as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return VagaResponse(**_json(analise.vaga))


@router.post("/{vaga_id}/curriculo", response_model=GeracaoResponse, summary="Gera o currículo")
async def post_curriculo(
    vaga_id: UUID,
    _: UsuarioLogado,
    com_pdf: bool = True,
    reanalisar: bool = False,
) -> GeracaoResponse:
    """Gera o currículo. Com `reanalisar=true`, é o botão "analisar + gerar".

    O combo existe porque as duas etapas quase sempre andam juntas depois de eu
    editar a descrição da vaga — e duas chamadas do painel deixariam a tela
    mostrando um currículo novo com o score velho no meio do caminho.
    """
    try:
        if reanalisar:
            await servico.analisar(vaga_id, forcar=True)
        g = await servico.gerar_curriculo(vaga_id, com_pdf=com_pdf)
    except vagas.VagaNaoEncontrada as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except perfil.PerfilAusente as e:
        raise HTTPException(status_code=409, detail=str(e)) from e

    return GeracaoResponse(
        vaga_id=str(vaga_id),
        curriculo=g.curriculo.como_json(),
        pdf=str(g.pdf) if g.pdf else None,
        rejeitados=g.curriculo.rejeitados,
        avisos=g.curriculo.avisos,
        vaga=VagaResponse(**_json(await na_sessao(vagas.obter, vaga_id))),
    )


@router.get(
    "/{vaga_id}/curriculo.pdf",
    response_class=FileResponse,
    summary="Baixa o PDF do currículo gerado",
)
async def get_curriculo_pdf(vaga_id: UUID, _: UsuarioLogado, session: Sessao) -> FileResponse:
    """O arquivo, para conferir a formatação com os próprios olhos.

    É `GET` e devolve o PDF direto: assim o link abre no visualizador do
    navegador, que é onde dá para ver se o layout quebrou — e o ATS lê o mesmo
    arquivo que eu estou vendo.
    """
    try:
        caminho, nome = await servico.pdf_da_vaga(session, vaga_id)
    except vagas.VagaNaoEncontrada as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except servico.SemCurriculo as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except perfil.PerfilAusente as e:
        raise HTTPException(status_code=409, detail=str(e)) from e

    # `inline` para abrir na aba; o navegador ainda oferece salvar.
    return FileResponse(
        caminho,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{nome}"'},
    )


@router.get(
    "/{vaga_id}/curriculo.txt",
    response_model=CurriculoTextoResponse,
    summary="O currículo em texto, para editar",
)
async def get_curriculo_texto(vaga_id: UUID, _: UsuarioLogado, session: Sessao) -> CurriculoTextoResponse:
    """O que a gaveta abre no editor.

    Sai do `curriculo_json`, a mesma fonte que o `curriculo.pdf` reimprime — o
    que eu leio aqui é o que sai no papel.
    """
    try:
        texto = await servico.texto_do_curriculo(session, vaga_id)
    except vagas.VagaNaoEncontrada as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except servico.SemCurriculo as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except perfil.PerfilAusente as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return CurriculoTextoResponse(vaga_id=str(vaga_id), texto=texto)


@router.put(
    "/{vaga_id}/curriculo",
    response_model=CurriculoTextoResponse,
    summary="Salva o currículo que eu editei à mão",
)
async def put_curriculo_texto(
    vaga_id: UUID, req: CurriculoTexto, _: UsuarioLogado, session: Sessao
) -> CurriculoTextoResponse:
    """Substitui o texto do currículo e reimprime o PDF.

    `PUT` e não `PATCH`: o corpo é o documento inteiro, não um pedaço dele.

    **A anti-alucinação não roda aqui, e é deliberado.** Ela existe para impedir
    que o *modelo* invente tecnologia que eu não tenho; quem escreveu agora fui
    eu. Se o meu texto cita algo fora do Perfil Mestre, o certo é o perfil ganhar
    o dado que falta.

    Devolve o texto relido do JSON gravado, e não o que foi enviado: o que o
    `de_texto` não conseguiu ler continua como estava, e a tela precisa mostrar
    o que ficou de verdade.
    """
    try:
        caminho = await servico.aplicar_texto_aprovado(session, vaga_id, req.texto, origem="painel")
        texto = await servico.texto_do_curriculo(session, vaga_id)
    except vagas.VagaNaoEncontrada as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except servico.SemCurriculo as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except perfil.PerfilAusente as e:
        raise HTTPException(status_code=409, detail=str(e)) from e

    return CurriculoTextoResponse(
        vaga_id=str(vaga_id), texto=texto, pdf=str(caminho) if caminho else None
    )


@router.post("/{vaga_id}/evento", response_model=VagaResponse, summary="Registra o que aconteceu")
async def post_evento(vaga_id: UUID, req: EventoRequest, _: UsuarioLogado, session: Sessao) -> VagaResponse:
    try:
        await vagas.registrar_evento(session, vaga_id, req.evento, detalhe=req.detalhe)
    except vagas.VagaNaoEncontrada as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except vagas.VagaErro as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return VagaResponse(**_json(await vagas.obter(session, vaga_id)))
