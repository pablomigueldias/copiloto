"""Anexa um arquivo em qualquer site: campo comum, escondido ou botão que abre a escolha.

Cada site recusa por um motivo (nome comprido, formato, tamanho) e quase nenhum avisa do mesmo
jeito. Por isso só conta como anexado se, depois de a página assentar, não surgiu erro.
"""
from __future__ import annotations

import re
from pathlib import PurePath

from app.core.logger import get_logger
from app.dominios.candidatura.preenchimento.sessao import NavegadorErro

logger = get_logger(__name__)

NOME_MAX = 50  # o menor limite que já vi (Bradesco)
_DO_COMPUTADOR = re.compile(
    r"^\s*(carregar|enviar|procurar|escolher|upload|browse|choose)\b.{0,20}\b(dispositivo|computador|arquivo|device|computer|file)\b.{0,12}$", re.I
)
_QUIETO = """([parada, limite]) => new Promise((fim) => {
  let quieto = setTimeout(acabou, parada);
  const fora = setTimeout(acabou, limite);
  const olho = new MutationObserver(() => { clearTimeout(quieto); quieto = setTimeout(acabou, parada); });
  function acabou() { olho.disconnect(); clearTimeout(quieto); clearTimeout(fora); fim(); }
  olho.observe(document.body, { childList: true, subtree: true });
})"""


class Recusado(NavegadorErro):
    """O site não ficou com o arquivo. O texto é para eu ler no painel."""


def nome_curto(nome: str, limite: int = NOME_MAX) -> str:
    """Corta entre palavras e mantém a extensão."""
    if len(nome) <= limite:
        return nome
    fim = PurePath(nome).suffix
    inteiro = nome.removesuffix(fim)
    corte = inteiro[:max(limite - len(fim), 1)]
    if inteiro[len(corte)] != "-":
        corte = corte.rpartition("-")[0] or corte
    return corte.rstrip("-") + fim


def aceita(accept: str, nome: str, tipo: str) -> bool:
    """O `accept` do campo: ".pdf, image/*, application/pdf". Vazio aceita tudo."""
    regras = [r.strip().lower() for r in (accept or "").split(",") if r.strip()]
    fim = PurePath(nome).suffix.lower()
    return not regras or any(
        r == "*/*" or r == tipo or (r.endswith("/*") and tipo.startswith(r[:-1])) or f".{r.lstrip('.')}" == fim for r in regras
    )


async def assentar(quadro, parada: int = 1000, limite: int = 8000) -> None:
    """Espera a página parar de mudar: é quando o erro aparece ou o site termina de ler o PDF."""
    await quadro.evaluate(_QUIETO, [parada, limite])


async def pelo_botao(pagina, quadro, botao, arquivo: dict) -> None:
    """O botão abre a escolha do arquivo, direto ou por uma janelinha."""
    from playwright.async_api import TimeoutError as Demorou

    async def pelo_clique(alvo) -> None:
        async with pagina.expect_file_chooser(timeout=4000) as escolha:
            await alvo.click(timeout=3000)
        await (await escolha.value).set_files(arquivo)

    try:
        await pelo_clique(botao)
    except Demorou:
        campo = quadro.locator('input[type="file"]')
        if await campo.count():
            await campo.last.set_input_files(arquivo, timeout=8000)
        else:
            await pelo_clique(quadro.get_by_text(_DO_COMPUTADOR).locator("visible=true").last)


async def anexar(pagina, quadro, alvo, arquivo: dict, recusas: set[str]) -> None:
    """`recusas`: os erros que este site já me deu. Na nova tentativa, eles ainda estão na tela."""
    e_campo = await alvo.evaluate("e => e.tagName === 'INPUT'")
    accept = await alvo.get_attribute("accept") if e_campo else ""
    if not aceita(accept, arquivo["name"], arquivo["mimeType"]):
        raise Recusado(f"O site só aceita {accept}, e o meu arquivo é {PurePath(arquivo['name']).suffix}.")
    erros = "(e) => window.__copilotoErros?.(e) || []"
    for _ in range(2):
        dono = await alvo.element_handle()  # o rótulo do campo pode mudar; ele, não
        antes = set(await dono.evaluate(erros)) - recusas
        if e_campo:
            await alvo.set_input_files(arquivo, timeout=8000)
        else:
            await pelo_botao(pagina, quadro, alvo, arquivo)
        await assentar(quadro)
        if not await alvo.count():
            return  # o site trocou o campo pelo nome do arquivo
        novos = [t for t in await alvo.first.evaluate(erros) if t not in antes]
        if not novos:
            return
        recusas.update(novos)
        logger.info("Formulário: o site recusou o anexo")
        limite = re.search(r"(\d+)\s*(caracter|character)", novos[0], re.I)
        if not limite or int(limite[1]) >= len(arquivo["name"]):
            break
        arquivo = {**arquivo, "name": nome_curto(arquivo["name"], int(limite[1]))}
    # Há site que recusa e deixa o arquivo no campo: sem a marca, o leitor o tomaria por anexado.
    await alvo.first.evaluate("e => { e.dataset.copilotoRecusado = [...(e.files || [])].map((f) => f.name).join(', '); }")
    raise Recusado(f"O site recusou o arquivo: {novos[0]}")
