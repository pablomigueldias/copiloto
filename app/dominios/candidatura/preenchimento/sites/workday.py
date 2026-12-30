"""Workday (`myworkdayjobs.com`): datas em pedaços, buscas que pedem Enter e um painel por item.

O `data-automation-id` é o mesmo em todas as empresas.
"""
from __future__ import annotations

import asyncio
import re

from app.dominios.candidatura.perfil import Fatos, lista_de_idiomas, normalizar
from app.dominios.candidatura.preenchimento.regras import rotulo_limpo
from app.dominios.candidatura.preenchimento.sites import busca

LISTAS = {"combo", "varios", "lista"}
# As certificações vêm de uma lista fechada da empresa, e o painel sem par nela impede de
# avançar: quem cuida delas é `certificar`.
NAO_ADICIONAR = {"curso"}
OUTRO = re.compile(r"(outr[oa]s?|others?)(\s*([(/-]|certifica).*)?", re.I)

# Um painel por vez: ao clicar, o site troca o botão. O id leva quantos já há, então cada
# clique acontece uma vez só, e nunca há mais painéis do que itens no perfil.
A_CLICAR = """(faltam) => {
  for (const [parte, nome] of [["exp", /^experi[eê]ncia/i], ["form", /^forma[cç]/i], ["idioma", /^idioma/i]]) {
    const secao = [...document.querySelectorAll('[role="group"][aria-labelledby$="-section"]')]
      .find((s) => nome.test(s.querySelector("h4")?.textContent || ""));
    const botao = secao?.querySelector('[data-automation-id="add-button"]');
    const ha = secao?.querySelectorAll('[role="group"][aria-labelledby$="-panel"]').length;
    if (!botao || ha >= faltam[parte]) continue;
    botao.id = `copiloto-mais-${parte}-${ha}`;
    return [botao.id];
  }
  return [];
}"""

# As datas ("MM/AAAA" ou "DD/MM/AAAA", um campo invisível por pedaço) e as buscas, com o que já foi escolhido nelas.
# "Outro" não diz qual é o certificado: `certificar` anota o nome no painel, e a data e o anexo saem dele.
CAMPOS = """() => {
  const limpo = (t) => (t || "").replace(/\\s+/g, " ").trim();
  const marca = (e) => (e.dataset.copiloto ??= String(++window.__copiloto));
  const secao = (e) => limpo((e.closest('[aria-labelledby$="-panel"]')?.querySelector("h5") ||
    e.closest('[aria-labelledby$="-section"]')?.querySelector("h4"))?.textContent);
  const rotulo = (e) => limpo(e.closest('[data-automation-id^="formField"]')?.querySelector("label,legend")?.textContent);
  const parte = (e, nome) => limpo(e.querySelector(`[data-automation-id="dateSection${nome}-display"]`)?.textContent);
  const datas = [...document.querySelectorAll('[data-automation-id="dateInputWrapper"]')].filter((e) => e.checkVisibility()).map((e) => {
    const mes = parte(e, "Month"), ano = parte(e, "Year"), soAno = !e.querySelector('[data-automation-id="dateSectionMonth-input"]');
    const dia = e.querySelector('[data-automation-id="dateSectionDay-input"]') ? parte(e, "Day") : "01";
    const cheio = /^\\d{4}$/.test(ano) && (soAno || (/^\\d+$/.test(mes) && /^\\d+$/.test(dia)));
    return { id: marca(e), rotulo: rotulo(e), tipo: "data", opcoes: [], obrigatorio: /\\*/.test(rotulo(e)), so_ano: soAno, secao: secao(e),
      atual: !cheio ? "" : soAno ? ano : `${dia.padStart(2, "0")}/${mes.padStart(2, "0")}/${ano}` };
  });
  const buscas = [...document.querySelectorAll('[data-automation-id="multiSelectContainer"] input')].filter((e) => e.checkVisibility()).map((e) => {
    const escolhidos = [...e.closest('[data-automation-id^="formField"]').querySelectorAll('[data-automation-id="selectedItem"]')].map((x) => limpo(x.innerText));
    const varios = /skills/i.test(e.id);
    return { id: marca(e), rotulo: rotulo(e), tipo: varios ? "varios" : "combo", opcoes: [], obrigatorio: e.getAttribute("aria-required") === "true",
      secao: secao(e), atual: (/^(outr|other)/i.test(escolhidos[0]) && e.closest('[aria-labelledby$="-panel"]')?.dataset.copilotoCertificado) || [...new Set(escolhidos)].join(" | ") };
  });
  return [...datas, ...buscas].filter((c) => c.rotulo);
}"""

_CHAVES = {
    "exp": {"titulo do cargo": "exp_cargo", "empresa": "exp_empresa", "de": "exp_inicio", "ate": "exp_fim",
            "descricao da funcao": "exp_descricao", "localizacao": "pergunta"},
    "form": {"escola ou universidade": "form_instituicao", "grau": "form_nivel", "diploma": "form_nivel",
             "grau academico": "form_nivel", "instituicao de ensino ou universidade": "form_instituicao",
             "area de estudo": "form_curso", "de": "form_inicio", "ate": "form_fim"},
    "curso": {"certificacao": "curso_nome", "numero da certificacao": "curso_numero",
              "data de emissao": "curso_emissao", "data de vencimento": "ignorar"},  # os meus não vencem
}


def arrumar(campos: list[dict], fatos: Fatos) -> list[dict]:
    """Diz na seção de qual idioma é cada painel: "Idiomas 2" vira "Idiomas: inglês".

    E, sem a certificação escolhida, a data e o anexo dela ainda não são de nenhuma.
    """
    sem_nome = {c["secao"] for c in campos if rotulo_limpo(c["rotulo"]) == "certificacao" and not c["atual"]}
    campos = [c for c in campos if c["secao"] not in sem_nome or rotulo_limpo(c["rotulo"]) == "certificacao"]
    livres = [nome for nome, _ in lista_de_idiomas(fatos)]
    paineis = {c["secao"]: "" for c in campos if re.match(r"idiomas? \d+$", normalizar(c["secao"]))}
    escritos = {c["secao"]: c["atual"] for c in campos if c["secao"] in paineis and rotulo_limpo(c["rotulo"]) == "idioma"}
    # Primeiro os que já têm idioma escolhido; os vazios ficam com o que sobrar, na ordem.
    for painel in sorted(paineis, key=lambda p: not escritos.get(p)):
        escrito = normalizar(escritos.get(painel, ""))
        paineis[painel] = next((n for n in livres if not escrito or escrito.startswith(normalizar(n))), "")
        if paineis[painel]:
            livres.remove(paineis[painel])
    return [{**c, "secao": f"Idiomas: {nome}"} if (nome := paineis.get(c["secao"])) else c for c in campos]


def resposta(rotulo: str, secao: str, fatos: Fatos, respostas: dict[str, str]) -> tuple[str, str] | None:
    if secao.startswith("Currículo") and rotulo.startswith("arraste"):
        return "curriculo", ""  # com o anexo de um certificado na página, este não é mais o único
    if secao.startswith("Idiomas: "):
        nome = secao.removeprefix("Idiomas: ")
        nivel = dict(lista_de_idiomas(fatos)).get(nome, "")
        if rotulo == "idioma":
            return "idioma", nome
        if re.search(r"\b(fluente|nativ[oa])\b", rotulo):
            return "idioma", "Sim" if re.match(r"nativ|fluente", normalizar(nivel)) else "Não"
        return "idioma", nivel
    parte = "exp" if secao.startswith("Experiência") else "form" if secao.startswith("Formação") else "curso" if secao.startswith("Certifica") else ""
    if parte == "exp" and rotulo.endswith("trabalhando aqui"):
        return "exp_atual", ""
    # "De (efetivo ou esperado)", "Até…": o começo é que diz.
    data = re.match(r"(de|ate)\b", rotulo) if parte in ("exp", "form") else None
    chave = _CHAVES.get(parte, {}).get(rotulo) or (data and _CHAVES[parte][data[1]])
    return (chave, "") if chave else None


async def escrever_data(alvo, valor: str) -> None:
    """Cada pedaço é um campo invisível, e só o que aparece por cima diz se ficou."""
    *_, dia, mes, ano = ["", "", *valor.split("/")]
    for nome, texto in (("Day", dia), ("Month", mes), ("Year", ano)):
        campo = alvo.locator(f'[data-automation-id="dateSection{nome}-input"]')
        if not await campo.count():
            continue
        await campo.focus(timeout=5000)
        await campo.press_sequentially(texto, delay=80)
        await alvo.page.wait_for_function(
            "([e, q, v]) => Number(e.querySelector(q)?.textContent) === Number(v)",
            arg=[await alvo.element_handle(), f'[data-automation-id="dateSection{nome}-display"]', texto], timeout=4000,
        )


async def _e_botao(alvo) -> bool:
    return await alvo.evaluate("e => e.tagName === 'BUTTON'")


async def _abrir(quadro, alvo):
    """As opções desta lista, e só dela: as habilidades já escolhidas também são `option`."""
    if await alvo.get_attribute("aria-expanded") != "true":
        await alvo.click(timeout=5000)
    await quadro.wait_for_function(
        "(e) => document.getElementById(e.getAttribute('aria-controls'))?.querySelector('[role=\"option\"]')",
        arg=await alvo.element_handle(), timeout=4000,
    )
    return quadro.locator(f'[id="{await alvo.get_attribute("aria-controls")}"] [role="option"]')


async def _escolher_da_lista(quadro, alvo, valor: str, mesma) -> list[str] | None:
    lista = await _abrir(quadro, alvo)
    textos = [" ".join(t.split()) for t in await lista.all_inner_texts()]
    certas = [i for i, t in enumerate(textos) if mesma(t, valor)]
    if len(certas) != 1:
        await alvo.press("Escape")
        return textos[:60]
    await lista.nth(certas[0]).click(timeout=3000)
    return None


async def opcoes(quadro, alvo) -> list[str]:
    if not await _e_botao(alvo):
        return []  # só aparecem ao buscar
    lista = await _abrir(quadro, alvo)
    textos = [" ".join(t.split()) for t in await lista.all_inner_texts()]
    await alvo.press("Escape")
    # "Selecione uma opção" é a primeira da lista.
    return [t for t in textos if t and not normalizar(t).startswith("selecion")][:200]


async def escolher(quadro, alvo, valor: str, mesma) -> list[str] | None:
    if await _e_botao(alvo):
        return await _escolher_da_lista(quadro, alvo, valor, mesma)
    if (await alvo.get_attribute("id") or "").startswith("certification"):  # um painel que o dono abriu
        vistas = await _escolher_certificado(quadro, alvo, valor, mesma)
        await _fechar(quadro, alvo)
        return vistas
    # A faculdade e o curso podem ter mais palavras no site ("Faculdade X Tecnologia"). Habilidade
    # não: "SQL Server" não é "SQL".
    varios = "skills" in (await alvo.get_attribute("id") or "")

    def serve(texto: str, v: str) -> bool:
        return mesma(texto, v) or (not varios and normalizar(texto).startswith(f"{normalizar(v)} "))

    vistas: list[str] = []
    feitos = 0
    for v in valor.split(" | "):
        async def ficou(v=v) -> str:
            return v if any(serve(t, v) for t in await _escolhidos(alvo)) else ""

        # Clicar de novo no que já está escolhido tiraria a escolha.
        parecidas = None if await ficou() else await busca.escolher(
            lambda texto, v=v: _buscar(quadro, alvo, texto, lambda t: serve(t, v)), v, mesma, ficou, sozinho=True)
        feitos += parecidas is None
        vistas += [p for p in parecidas or [] if p not in vistas]
    await _fechar(quadro, alvo)
    return None if feitos else vistas[:60]


def _campo(alvo):
    return alvo.locator('xpath=ancestor::*[starts-with(@data-automation-id, "formField")][1]')


async def _escolhidos(alvo) -> list[str]:
    return await busca.textos_de(_campo(alvo).locator('[data-automation-id="selectedItem"]'))


def _sugestoes(quadro):
    # O que já está escolhido usa a mesma etiqueta das sugestões.
    return quadro.locator('[data-automation-id="promptOption"]:visible').and_(
        quadro.locator(':not([data-automation-id="selectedItem"] *)'))


async def _buscar(quadro, alvo, texto: str, serve):
    lista, havia = _sugestoes(quadro), await _escolhidos(alvo)
    await alvo.click(timeout=5000)
    await alvo.fill("")
    await alvo.press_sequentially(texto, delay=50)
    velhos = await busca.textos_de(lista)
    await alvo.press("Enter")  # nesta caixa, Enter busca: não envia nada
    textos = await busca.esperar(lista, velhos)
    escolhidos = await _escolhidos(alvo)
    for t in escolhidos:  # com um resultado só, o site escolhe sozinho, mesmo que seja outra coisa
        if t not in havia and not serve(t):
            await _campo(alvo).locator('[data-automation-id="selectedItem"]').filter(has_text=t).locator(
                '[data-automation-id="DELETE_charm"]').click(timeout=3000)
            textos = [*textos, t]
    if not textos and not escolhidos:
        await busca.guardar("myworkdayjobs.com", await quadro.locator("body").evaluate("e => e.innerHTML"))
    return lista, textos


async def _fechar(quadro, alvo) -> None:
    """Aberta, a lista cobre os campos de baixo. Ela só fecha com um clique fora: no título da parte."""
    await alvo.fill("")
    await alvo.press("Escape")
    await alvo.blur()
    await asyncio.sleep(0.3)
    if await _sugestoes(quadro).count():
        grupo = alvo.locator('xpath=ancestor::*[@role="group"][.//h4 or .//h5][1]')
        await (grupo if await grupo.count() else quadro).locator("h3:visible, h4:visible, h5:visible").first.click(timeout=3000)
        await asyncio.sleep(0.3)


async def _escolher_certificado(quadro, alvo, nome: str, mesma) -> list[str] | None:
    """O nome na lista da empresa ou, sem ele, "Outro". None: escolhi; senão, as que apareceram."""
    vistas: list[str] = []
    for texto in (nome, "Outro", "Other"):
        def serve(t: str, texto=texto) -> bool:
            return mesma(t, nome) if texto == nome else bool(OUTRO.fullmatch(t))

        lista, textos = await _buscar(quadro, alvo, texto, serve)
        certas = [i for i, t in enumerate(textos) if serve(t)]
        if not await _escolhidos(alvo) and certas and (len(certas) == 1 or texto != nome):
            await lista.nth(certas[0]).click(timeout=3000)
            await asyncio.sleep(0.3)
        if await _escolhidos(alvo):
            await alvo.evaluate("""(e, nome) => {
              const painel = e.closest('[aria-labelledby$="-panel"]');
              if (painel) painel.dataset.copilotoCertificado = nome;
            }""", nome)
            return None
        vistas += [t for t in textos if t not in vistas]
    return vistas[:60]


async def certificar(quadro, nome: str, mesma) -> bool | None:
    """Abre um painel e escolhe este certificado. Sem ele nem "Outro" na lista, tiro o painel vazio.

    None: esta página não tem a parte de certificações, ou o dono já abriu um painel nela.
    """
    secao = quadro.locator('[role="group"][aria-labelledby$="-section"]').filter(
        has=quadro.locator("h4", has_text=re.compile(r"^certifica", re.I)))
    paineis = secao.locator('[role="group"][aria-labelledby$="-panel"]')
    n = await paineis.count()
    if not await secao.count() or n != await secao.locator("[data-copiloto-certificado]").count():
        return None
    await secao.locator('[data-automation-id="add-button"]').click(timeout=5000)
    painel = paineis.nth(n)
    feito = False
    try:
        alvo = painel.locator('[data-automation-id="multiSelectContainer"] input')
        feito = await _escolher_certificado(quadro, alvo, nome, mesma) is None
        await _fechar(quadro, alvo)
    finally:
        if not feito:
            await painel.locator("button", has_text=re.compile("excluir|remover|delete", re.I)).first.click(timeout=5000)
            await quadro.wait_for_function(
                "([q, n]) => [...document.querySelectorAll(q)].filter((e) => /^certifica/i.test(e.innerText)).length <= n",
                arg=['[role="group"][aria-labelledby$="-panel"]', n], timeout=5000)
    return feito
