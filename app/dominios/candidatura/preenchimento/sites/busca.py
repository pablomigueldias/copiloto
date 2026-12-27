"""Campo de busca que só mostra opções depois de digitar: o que é igual entre os sites que usam isso."""
from __future__ import annotations

import asyncio

from app.core.config import DATA_DIR
from app.core.logger import get_logger

logger = get_logger(__name__)


async def textos_de(sugestoes) -> list[str]:
    return [" ".join(t.split()) for t in await sugestoes.all_inner_texts()]


async def esperar(sugestoes, velhos: list[str] | None = None) -> list[str]:
    """Os textos das sugestões, quando elas param de mudar.

    `velhos`: o que a busca anterior deixou na tela. Até a resposta chegar, é isso que aparece.
    """
    antes: list[str] = []
    for i in range(8):
        await asyncio.sleep(0.5)
        textos = await textos_de(sugestoes)
        if velhos and textos == velhos and i < 5:
            continue
        if textos and textos == antes:
            break
        antes = textos
    return antes


async def escolher(buscar, valor: str, mesma, ficou, *, sozinho: bool = False) -> list[str] | None:
    """`buscar(texto)` devolve (sugestões, textos); `ficou()`, o que o campo mostra.

    `sozinho`: o site escolhe sem clique quando só há uma. Nos outros, o campo mostra o que
    digitei, e isso não é escolha.

    Escolhe a de nome igual. Sem ela, devolve as parecidas, para eu ou o Claude escolher.
    """
    vistas: list[str] = []
    # O nome inteiro primeiro; depois, as palavras que mais dizem.
    palavras = sorted({p for p in valor.split() if len(p) > 4}, key=len, reverse=True)[:3]
    for texto in (valor, *(p for p in palavras if p != valor)):
        sugestoes, textos = await buscar(texto)
        certas = [i for i, t in enumerate(textos) if mesma(t, valor)]
        if len(certas) != 1:
            certas = []
        else:
            await sugestoes.nth(certas[0]).click(timeout=3000)
            await asyncio.sleep(0.3)
        if (certas or sozinho) and mesma(await ficou(), valor):
            return None
        vistas += [t for t in textos if t and t not in vistas]
    logger.info(f"Formulário: a busca não tem este nome; {len(vistas)} parecidos")
    return vistas[:60]


async def guardar(nome: str, html: str) -> None:
    """Como a busca aberta é feita, quando nada apareceu: para consertar o módulo do site."""
    pasta = DATA_DIR / "formularios"
    pasta.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread((pasta / f"{nome}-busca.html").write_text, html, encoding="utf-8")
