"""Schemas da transcrição — /api/transcricao/*."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

# 'estudo' é nota de aula; 'projeto' é plano do que fazer, em Pessoal/Projeto.
Formato = Literal["estudo", "projeto"]


class IniciarRequest(BaseModel):
    # 'sistema' grava o que está tocando (vídeo, reunião); 'mic', a minha voz.
    fonte: str = Field(default="sistema", pattern="^(sistema|mic)$")
    formato: Formato = "estudo"


class YoutubeRequest(BaseModel):
    link: str = Field(min_length=5, max_length=500)
    formato: Formato = "estudo"


class FormatoRequest(BaseModel):
    formato: Formato


class TrechoVivo(BaseModel):
    """Um pedaço de 20 s, como a tela mostra: com o relógio e o ✕."""

    indice: int
    segundo: int
    relogio: str
    texto: str
    # Pré-marcado, nunca removido sozinho: "assine o curso completo" aparece em
    # aula sobre marketing, e apagar por conta própria perderia conteúdo real.
    anuncio: bool = False
    # Já entrou num bloco reescrito: o ✕ desabilita, porque cortar agora
    # obrigaria a refazer a reescrita daquele bloco.
    processado: bool = False


class Sugestao(BaseModel):
    """O que o Claude propôs — tudo editável na tela antes de salvar."""

    titulo: str
    resumo: str = ""
    destaques: list[str] = []
    pasta: str = ""
    tags: list[str] = []
    conceitos: list[str] = []
    # O que o glossário corrigiu: é assim que eu descubro o que acrescentar nele.
    corrigidos: list[str] = []
    nome_arquivo: str = ""
    palavras: int = 0
    # As notas que já falam do mesmo assunto — a evidência de que a pasta
    # sugerida faz sentido, e os wikilinks que a nota nova vai carregar.
    relacionadas: list[str] = []


class EstadoTranscricao(BaseModel):
    estado: str                      # ocioso | gravando | processando | revisar
    # O que o servidor está fazendo agora — transcrevendo | reescrevendo |
    # fichando. Sem isto a tela só sabia "processando", e ficava muda 3 minutos.
    etapa: str | None = None
    fonte: str = "sistema"
    formato: Formato = "estudo"
    # O título do vídeo, quando a fonte é um link do YouTube.
    titulo: str | None = None
    segundos: int = 0
    palavras: int = 0
    # "bloco 3 de 6": quantos blocos já foram reescritos, e quantos a nota terá.
    # Durante a gravação o total é uma previsão que cresce; depois do parar, exato.
    bloco: int = 0
    blocos: int = 0
    trechos: list[TrechoVivo] = []
    erro: str | None = None
    sugestao: Sugestao | None = None


class SalvarRequest(BaseModel):
    titulo: str = Field(min_length=2, max_length=120)
    pasta: str = Field(default="", max_length=200)
    tags: list[str] = []
    nome_arquivo: str | None = None


class NotaSalva(BaseModel):
    caminho: str
