"""BTG Pactual: listas que já estão na página, escondidas ao lado de um campo que não deixa
digitar, e buscas com sugestões ("Nome da Universidade", "Disciplina") num componente fechado.
"""
from __future__ import annotations

import asyncio

from app.dominios.candidatura.perfil import Fatos, normalizar
from app.dominios.candidatura.preenchimento.sites import busca

LISTAS = {"lista", "combo"}
NAO_ADICIONAR = {"curso"}  # "Adicionar curso" é outra faculdade, não um curso livre
ANTES_DE_LER = """() => document.querySelectorAll("btg-select input[readonly]").forEach((e) => { e.dataset.copilotoLista = "1"; })"""

# As buscas, que ficam dentro do componente. O localizador do Playwright entra nele sozinho.
CAMPOS = """() => [...document.querySelectorAll("app-input-autocomplete")].map((caixa) => {
  const e = caixa.shadowRoot?.querySelector("input");
  return e && e.checkVisibility() && {
    id: (e.dataset.copiloto ??= String(++window.__copiloto)), tipo: "combo", opcoes: [], obrigatorio: true,
    rotulo: (caixa.shadowRoot.querySelector("label")?.textContent || e.placeholder).replace(/\\s+/g, " ").trim(),
    secao: "Formação", atual: e.value.trim(),
  };
}).filter(Boolean)"""

_CHAVES = {"ano de conclusao": "form_fim", "mes de conclusao": "form_fim", "grau": "form_nivel", "disciplina": "form_curso"}
# Só o dono sabe: não é a pretensão salarial, nem coisa que o perfil conte.
_SO_EU = ("poderia fornecer seus dados de remuneracao", "caso possua vr/va", "possui parentesco", "nivel de ensino superior")


def resposta(rotulo: str, secao: str, fatos: Fatos, respostas: dict[str, str]) -> tuple[str, str] | None:
    if rotulo.startswith("nome da universidade"):
        return "form_instituicao", ""
    if rotulo.startswith(_SO_EU):
        return "so_eu", ""
    if rotulo.startswith("com qual raca") and respostas.get("raca"):
        return "site", respostas["raca"]
    if rotulo.startswith("orientacao sexual") and respostas.get("orientacao sexual"):
        return "site", respostas["orientacao sexual"]
    if "tipo de deficiencia" in rotulo and normalizar(respostas.get("possui deficiencia") or "") == "nao":
        return "site", "Não sou PCD"
    chave = _CHAVES.get(rotulo)
    return (chave, "") if chave else None


def _da_caixa(alvo):
    return alvo.locator("xpath=ancestor::btg-select[1]").locator('[role="option"]')


async def _e_busca(alvo) -> bool:
    return await alvo.evaluate("e => e.getRootNode() !== document")


async def _buscar(quadro, alvo, texto: str):
    """Digita e espera as sugestões pararem de mudar: (as opções, os textos)."""
    n = await alvo.get_attribute("data-copiloto")
    caixa = quadro.locator("app-input-autocomplete").filter(has=quadro.locator(f'[data-copiloto="{n}"]'))
    sugestoes = caixa.locator('[role="option"]:visible, li:visible')
    await alvo.click(timeout=5000)
    await alvo.fill("")
    await alvo.press_sequentially(texto, delay=60)
    textos = await busca.esperar(sugestoes)
    if not textos:
        await busca.guardar("btgpactual.com", await caixa.first.evaluate("e => e.shadowRoot.innerHTML"))
    return sugestoes, textos


async def _escolher_na_busca(quadro, alvo, valor: str, mesma) -> list[str] | None:
    vistas = await busca.escolher(lambda texto: _buscar(quadro, alvo, texto), valor, mesma, alvo.input_value)
    if vistas is not None:
        await alvo.fill("")
        await alvo.blur()
    return vistas


async def opcoes(quadro, alvo) -> list[str]:
    if await _e_busca(alvo):
        return []  # só aparecem ao digitar
    return [t for x in await _da_caixa(alvo).all_text_contents() if (t := " ".join(x.split()))]


async def escolher(quadro, alvo, valor: str, mesma) -> list[str] | None:
    """Escolhe e confere que ficou. Sem a opção, devolve as que viu."""
    if await _e_busca(alvo):
        return await _escolher_na_busca(quadro, alvo, valor, mesma)
    vistas = await opcoes(quadro, alvo)
    certas = [i for i, t in enumerate(vistas) if mesma(t, valor)]
    if len(certas) != 1:
        return vistas
    await alvo.click(timeout=5000)
    # Lista perto do fim da página abre fora do alcance do mouse; o valor é conferido abaixo.
    await _da_caixa(alvo).nth(certas[0]).evaluate("e => e.click()")
    await asyncio.sleep(0.2)
    return None if mesma(await alvo.input_value(), valor) else vistas
