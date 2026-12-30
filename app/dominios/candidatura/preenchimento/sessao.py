"""A vaga aberta: o que já li e escrevi nela, e de quem é a vez de mexer na página."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field

from app.dominios.candidatura import perfil
from app.dominios.candidatura.preenchimento.regras import Campo

try:
    from playwright.async_api import Error
except ImportError:  # vem no extra `ui`: sem ele, o resto da API funciona

    class Error(Exception): ...


INTERVALO = 1.5
PAUSA = 0.5  # segundos entre um campo e outro: há site que não acompanha mais rápido
MINHA_VEZ = 5.0  # segundos sem o dono mexer na página até eu voltar a mexer


class NavegadorErro(Exception):
    """O que dá para explicar na tela."""


@dataclass
class Sessao:
    contexto: object
    pw: object
    vaga_id: str | None
    plataforma_id: str | None
    liberados: set[str]
    fatos: perfil.Fatos
    vaga: object | None
    fase: str = "abrindo"  # abrindo | login | lendo | preenchendo | esperando | sua_vez | parado | liberar | erro
    aviso: str = ""
    pedir_site: str = ""
    abas: list = field(default_factory=list)  # as que eu abri; as outras são do dono do Chrome
    campos: list[Campo] = field(default_factory=list)
    quadros: dict[str, object] = field(default_factory=dict)
    assinatura: tuple = ()
    pausado: bool = False
    # O site limpa o campo depois de receber o arquivo: sem isto eu anexaria de novo.
    anexados: set[tuple] = field(default_factory=set)
    recusas: set[str] = field(default_factory=set)  # o que os sites disseram ao recusar um anexo
    escrevendo: bool = False
    usados: dict = field(default_factory=dict)  # o que o site já mostra como cadastrado
    # O mesmo, somando as telas anteriores: o formulário aberto costuma esconder a lista (Catho).
    vistos: dict[str, set[int]] = field(default_factory=dict)
    texto: str = ""  # a página na última leitura
    listas: dict[str, str] = field(default_factory=dict)  # a última página em que cada lista estava à vista
    repetidos: set[str] = field(default_factory=set)  # partes em que um item pode já estar lá com outro nome
    adicionar: dict[str, int] = field(default_factory=dict)  # quantos faltam, onde há "adicionar"
    icones: set[str] = field(default_factory=set)  # partes com um "+" sem texto
    opcoes: dict[tuple, list[str]] = field(default_factory=dict)  # listas grandes que já abri
    sem_resposta: set[tuple] = field(default_factory=set)  # o Claude já disse que não sabe
    escolhidos: set[tuple] = field(default_factory=set)  # campos de várias escolhas já feitos
    falharam: set[tuple] = field(default_factory=set)  # o site recusou: não insisto sozinho
    tentados: set[tuple] = field(default_factory=set)  # o que já comecei a cadastrar sozinho
    lote: asyncio.Task | None = None  # cadastrando todos
    tarefa: asyncio.Task | None = None
    pesquisa: asyncio.Task | None = None  # quanto pedir nesta vaga
    respostas: asyncio.Task | None = None  # o que o Claude responde por mim
    fecho: asyncio.Task | None = None  # guardada para o Python não descartar no meio
    trava: asyncio.Lock = field(default_factory=asyncio.Lock)


def esquecer_anexo(s: Sessao, certificado: str) -> None:
    """Painel novo deste certificado: o PDF que anexei no anterior não está neste."""
    s.anexados = {a for a in s.anexados if a[2] != f"certificado:{certificado}"}


def pagina_de(s: Sessao):
    # A última aba: "Candidatar-se" costuma abrir uma nova.
    if not s.abas:
        raise NavegadorErro("A janela da vaga foi fechada.")
    return s.abas[-1]


async def dono_mexendo(s: Sessao) -> bool:
    for quadro in pagina_de(s).frames:
        with suppress(Error):  # quadro que saiu da página
            if await quadro.evaluate("() => Date.now() - (window.__copilotoDono || 0)") < MINHA_VEZ * 1000:
                return True
    return False


async def ceder(s: Sessao) -> bool:
    """Espera o dono terminar o que está fazendo na página. Diz se precisou esperar."""
    esperei = False
    while not s.pausado and await dono_mexendo(s):
        s.fase, esperei = "sua_vez", True
        await asyncio.sleep(0.3)
    return esperei


@asynccontextmanager
async def agindo(s: Sessao):
    """O mouse e as teclas daqui de dentro são meus, não do dono."""

    async def avisar(sim: bool) -> None:
        for quadro in pagina_de(s).frames:
            with suppress(Error):
                await quadro.evaluate("(sim) => { window.__copilotoAgindo = sim; }", sim)

    await avisar(True)
    try:
        yield
    finally:
        await avisar(False)


async def mouse_ate(pagina, alvo) -> None:
    await alvo.scroll_into_view_if_needed(timeout=5000)
    if caixa := await alvo.bounding_box():
        await pagina.mouse.move(
            caixa["x"] + min(caixa["width"] / 2, 60), caixa["y"] + caixa["height"] / 2, steps=12
        )
