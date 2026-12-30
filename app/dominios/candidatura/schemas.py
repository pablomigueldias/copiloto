"""Schemas da candidatura — /api/vagas/*."""
from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class Passo(BaseModel):
    texto: str
    acao: str
    em: datetime | None = None
    hoje: bool = False


class MensagemRequest(BaseModel):
    texto: str = Field(min_length=5, max_length=20_000)
    canal: Literal["whatsapp", "email"] = "whatsapp"


class VincularRequest(BaseModel):
    vaga_id: UUID | None = None


class MensagemResponse(BaseModel):
    id: str
    canal: str
    remetente: str | None = None
    assunto: str | None = None
    texto: str
    recebida_em: datetime
    tipo: str | None = None
    resumo: str | None = None
    prazo: datetime | None = None
    ignorada: bool = False


class EmailSituacao(BaseModel):
    configurado: bool
    usuario: str | None = None
    novas: int = 0


class Certificado(BaseModel):
    nome: str
    instituicao: str | None = None
    ano: int | None = None
    carga: str | None = None
    tem_arquivo: bool = False


class SalarioFonte(BaseModel):
    site: str
    url: str
    cargo: str
    minimo: int
    maximo: int


class Salario(BaseModel):
    piso: int
    teto: int
    pedir: int
    pedir_pj: int
    cargo_usado: str
    nivel: str | None = None
    nivel_suposto: bool = False
    fontes: list[SalarioFonte]
    na_vaga: str | None = None
    em: datetime


class VagaRequest(BaseModel):
    descricao: str = Field(min_length=50, max_length=40_000)
    titulo: str | None = None
    empresa: str | None = None
    link: str | None = None
    fonte: str | None = None


class VagaPatch(BaseModel):
    """O que dá para corrigir na tela. Tudo opcional: PATCH, não PUT.

    `None` num campo enviado significa "limpa" — por isso o router distingue
    "não veio" de "veio vazio" com `exclude_unset`.
    """

    titulo: str | None = None
    empresa: str | None = None
    link: str | None = None
    fonte: str | None = None
    localizacao: str | None = None
    modelo: str | None = None
    senioridade: str | None = None
    contato_nome: str | None = None
    contato_email: str | None = None
    descricao: str | None = Field(default=None, max_length=40_000)
    notas: str | None = None
    status: str | None = None


class CurriculoTexto(BaseModel):
    """O currículo em texto puro — o formato do editor da gaveta.

    Texto e não JSON de propósito: é o que o `de_texto` sabe ler, é o que o ATS
    enxerga. Um editor de JSON pediria
    que eu acertasse chave e vírgula para corrigir uma frase.
    """

    texto: str = Field(min_length=1, max_length=60_000)


class CurriculoTextoResponse(BaseModel):
    vaga_id: str
    texto: str
    # `None` quando a edição não mudou nada — a tela não avisa "salvo" à toa.
    pdf: str | None = None


class EventoRequest(BaseModel):
    evento: str
    detalhe: str | None = None


class VagaResponse(BaseModel):
    id: str
    titulo: str
    empresa: str | None = None
    status: str
    link: str | None = None
    localizacao: str | None = None
    modelo: str | None = None
    senioridade: str | None = None
    contato_nome: str | None = None
    contato_email: str | None = None
    # Curta e escrita por mim: cabe na listagem sem pesar, e a gaveta precisa
    # dela de volta depois de salvar para não reenviar o mesmo texto.
    notas: str | None = None
    match_score: int | None = None
    analise_json: dict | None = None
    match_json: dict | None = None
    curriculo_json: dict | None = None
    curriculo_gerado_em: datetime | None = None
    created_at: datetime


class VagaLinha(BaseModel):
    """A vaga como a **tabela** precisa dela — e nada além disso.

    `VagaResponse` carrega `analise_json`, `match_json` e `curriculo_json`, que
    são quase todo o peso da resposta e não aparecem na listagem. Quem precisa
    deles é a gaveta, e ela chama `/api/vagas/{id}`.
    """

    id: str
    titulo: str
    empresa: str | None = None
    status: str
    match_score: int | None = None
    modelo: str | None = None
    localizacao: str | None = None
    senioridade: str | None = None
    # `bool` em vez dos 4 KB de `curriculo_json`: a tabela só mostra um ✓.
    tem_curriculo: bool = False
    proximo: Passo | None = None
    curriculo_gerado_em: datetime | None = None
    created_at: datetime


class PaginaVagas(BaseModel):
    total: int
    itens: list[VagaLinha]


class EventoResponse(BaseModel):
    evento: str
    detalhe: str | None = None
    ocorreu_em: datetime


class VagaDetalheResponse(VagaResponse):
    descricao: str
    historico: list[EventoResponse] = []
    proximo: Passo
    mensagens: list[MensagemResponse] = []
    texto_followup: str
    salario: Salario | None = None
    sites: list[str] = []
    certificados: list[Certificado] = []


class GeracaoResponse(BaseModel):
    vaga_id: str
    curriculo: dict
    pdf: str | None = None
    # O botão "analisar + gerar" devolve a vaga junto: a tela precisa do score
    # novo na mesma resposta, senão pisca o valor velho antes de recarregar.
    vaga: VagaResponse | None = None
    # O que a anti-alucinação derrubou e o que o ATS vai reclamar: a resposta
    # carrega os dois porque são o que decide se dá para enviar como está.
    rejeitados: list[str] = []
    avisos: list[str] = []


class MetricasResponse(BaseModel):
    funil: dict[str, int]
    por_status: dict[str, int]
    taxa_resposta: float | None = None
    dias_ate_resposta: float | None = None
    followup_vencido: int
    para_fazer: int = 0
    paradas: list[dict] = []
    score_medio: float | None = None


class PedidoDaVaga(BaseModel):
    nome: str
    vezes: int
    das_vagas: int
    tenho: bool
    # Projeto: os meus que comprovam. Conhecimento: os termos que me faltaram.
    detalhes: list[str] = []


class DemandaResponse(BaseModel):
    vagas: int
    mercado: list[PedidoDaVaga]
    projetos: list[PedidoDaVaga]
    faltam: list[PedidoDaVaga]
