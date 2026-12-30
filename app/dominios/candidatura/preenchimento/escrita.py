"""Escreve nos campos: digita, marca, escolhe em listas e anexa arquivos."""
from __future__ import annotations

import asyncio
import re

from app.core.db.session import na_sessao
from app.core.logger import get_logger
from app.dominios.candidatura import pdf, perfil, servico
from app.dominios.candidatura.preenchimento import anexos, formulario, sites
from app.dominios.candidatura.preenchimento.leitura import ler, reencontrar
from app.dominios.candidatura.preenchimento.regras import Campo, plataforma
from app.dominios.candidatura.preenchimento.sessao import (
    Error,
    NavegadorErro,
    Sessao,
    agindo,
    esquecer_anexo,
    mouse_ate,
    pagina_de,
)

logger = get_logger(__name__)


# Nome próprio: a lista do site só sugere, e o meu texto vale mesmo fora dela.
TEXTO_LIVRE = {"exp_empresa", "exp_cargo", "form_instituicao", "curso_nome", "curso_instituicao"}
# Muita lista desenhada não diz quais são as opções: são os textos que aparecem ao abrir.
_FOLHAS = """[...document.querySelectorAll("li,div,span,button,a,p")].filter((e) =>
  e.innerText && e.innerText.trim() && e.innerText.length < 120 && e.checkVisibility({visibilityProperty: true, opacityProperty: true})
  && ![...e.children].some((f) => (f.innerText || "").trim()) && !recolhido(e))"""
# A lista fechada pode já estar na página, dentro de uma caixa com altura zero.
_RECOLHIDO = """const recolhido = (e) => {
  for (let p = e.parentElement; p && p !== document.body; p = p.parentElement)
    if (p.clientHeight < 2 && p.scrollHeight > 2 && getComputedStyle(p).overflowY !== "visible") return true;
  return false;
};"""
ANTES = f"() => {{ {_RECOLHIDO} window.__copilotoAntes = new Set({_FOLHAS}); }}"
_NOVAS = f"""(minimo) => {{
  {_RECOLHIDO}
  document.querySelectorAll("[data-copiloto-novo]").forEach((e) => e.removeAttribute("data-copiloto-novo"));
  if ([...document.querySelectorAll('[role="option"]')].some((e) => e.checkVisibility())) return true;
  const novas = {_FOLHAS}.filter((e) => !window.__copilotoAntes?.has(e) && !e.closest("[data-copiloto-lista],[data-copiloto-escolhidos]")
    && (getComputedStyle(e).cursor === "pointer" || e.closest("li,button")));
  novas.forEach((e) => {{ e.dataset.copilotoNovo = "1"; }});
  return novas.length >= minimo;
}}"""


async def escrever(s: Sessao, c: Campo, *, depois: str = "preenchido") -> None:
    try:
        # Sair do campo anterior é o que faz o site recriar os outros: que seja antes do clique.
        await s.quadros[c.id].evaluate("async () => { document.activeElement?.blur(); await new Promise((r) => setTimeout(r, 60)); }")
        if not await _na_pagina(s, c):
            reencontrar(s, *(await ler(s))[:2])
        try:
            async with agindo(s):
                await _no_campo(s, c)
        except Error:
            if await _na_pagina(s, c):
                raise
            reencontrar(s, *(await ler(s))[:2])  # recriado no meio da escrita: só mais uma vez
            async with agindo(s):
                await _no_campo(s, c)
        c.situacao = depois
    except (Error, NavegadorErro, servico.SemCurriculo) as e:
        logger.info(f"Formulário: campo do tipo {c.tipo} não aceitou ({type(e).__name__})")
        c.situacao = "falhou"
        if isinstance(e, anexos.Recusado):
            c.avisos = [str(e)]


# O input costuma estar escondido atrás do rótulo.
CLICAR = "e => (e.checkVisibility() && e.getBoundingClientRect().width > 1 ? e : e.labels[0]).click()"


async def _na_pagina(s: Sessao, c: Campo) -> bool:
    n = c.id.split("-", 1)[1]
    return bool(await s.quadros[c.id].locator(f'[data-copiloto="{n}"],[data-copiloto-grupo="{n}"]').count())


async def _no_campo(s: Sessao, c: Campo) -> None:
    quadro, pagina = s.quadros[c.id], pagina_de(s)
    n = c.id.split("-", 1)[1]
    alvo = quadro.locator(f'[data-copiloto="{n}"]')
    if c.tipo == "file":
        arquivo = await _arquivo(s, c)
        url = pagina.url
        if e_botao := await alvo.evaluate("e => e.tagName !== 'INPUT'"):
            await mouse_ate(pagina, alvo)
            s.anexados.add((url, "", c.valor))  # o clique pode criar um campo, que seria lido como outro anexo
        try:
            if e_botao and (do_site := sites.do_site(plataforma(quadro.url), "anexar")):
                await do_site(pagina, quadro, alvo, arquivo)
            else:
                await anexos.anexar(pagina, quadro, alvo, arquivo, s.recusas)
        except (Error, NavegadorErro):
            s.anexados.discard((url, "", c.valor))
            raise
        c.atual, c.avisos = c.atual or "anexado", []
        s.anexados.add((url, c.rotulo, c.valor))
        return
    if c.caixas:
        await _marcar_caixas(quadro.locator(f'[data-copiloto-grupo="{n}"]'), c)
        return
    if c.tipo == "radio":
        opcoes = quadro.locator(f'[data-copiloto-grupo="{n}"]')
        for i in range(await opcoes.count()):
            if await opcoes.nth(i).get_attribute("data-copiloto-opcao") == c.valor:
                alvo = opcoes.nth(i)
                break
        else:
            raise NavegadorErro("opção não encontrada")
    await mouse_ate(pagina, alvo)
    if c.tipo in ("radio", "checkbox") and await alvo.evaluate("e => e.tagName !== 'INPUT'"):
        marcar = "true" if c.tipo == "radio" or c.valor == "Sim" else "false"
        if (await alvo.get_attribute("aria-checked") or "false") != marcar:
            await alvo.click(timeout=5000)
        if (await alvo.get_attribute("aria-checked") or "false") != marcar:
            raise NavegadorErro("a opção não ficou marcada")
    elif c.tipo in ("radio", "checkbox"):
        # `set_checked` clicaria no input, que costuma estar atrás do rótulo.
        marcar = c.tipo == "radio" or c.valor == "Sim"
        if await alvo.is_checked() != marcar:
            await alvo.evaluate(CLICAR)
        if await alvo.is_checked() != marcar:
            raise NavegadorErro("a opção não ficou marcada")
    elif c.tipo in sites.do_site(plataforma(quadro.url), "LISTAS", ()):
        vistas = await sites.do_site(plataforma(quadro.url), "escolher")(quadro, alvo, c.valor, formulario.mesma_opcao)
        if vistas is not None:
            c.opcoes = vistas
            raise NavegadorErro("a lista não tem esta opção")
        if c.chave == "curso_nome":
            esquecer_anexo(s, c.valor)
    elif c.tipo == "varios":
        await _escolher_varios(quadro, alvo, c)
        s.escolhidos.add((pagina.url, c.rotulo))
    elif c.tipo == "lista":
        await quadro.evaluate(ANTES)
        await alvo.click(timeout=5000)
        await _escolher_da_lista(quadro, alvo, c, formulario.valor_da_chave("estado", s.fatos))
    elif c.tipo == "select":
        await alvo.select_option(label=c.valor, timeout=5000)
    elif c.tipo == "data":
        await sites.do_site(plataforma(quadro.url), "escrever_data")(alvo, c.valor)
    elif c.tipo in ("date", "month", "time", "number", "range", "color"):
        await alvo.fill(c.valor, timeout=5000)
    else:
        await alvo.click(timeout=5000)
        await alvo.fill("", timeout=5000)
        await quadro.evaluate(ANTES)
        if len(c.valor) > 200:
            await alvo.fill(c.valor)
        else:
            texto = c.valor
            if c.chave == "telefone" and texto.startswith("+55") and await alvo.input_value():
                await alvo.press("End")  # o "+55" é fixo: digito só o resto
                texto = texto[3:]
            await alvo.press_sequentially(texto, delay=45)
        if re.fullmatch(r"[\d/]+", c.valor) and c.chave.endswith(("_inicio", "_fim", "_ano")):
            # O campo só de ano corta "12/2026" em "1220": melhor vazio do que errado.
            ficou = await alvo.input_value()
            if re.sub(r"\D", "", ficou) != re.sub(r"\D", "", c.valor):
                await alvo.fill("")
                raise NavegadorErro("o campo cortou a data")
        if c.tipo == "combo":
            try:
                await _escolher_da_lista(quadro, alvo, c, formulario.valor_da_chave("estado", s.fatos))
            except (NavegadorErro, Error) as e:
                if c.chave in TEXTO_LIVRE:
                    await alvo.blur()
                    await asyncio.sleep(0.3)
                    if (await alvo.input_value()).strip() == c.valor.strip():
                        c.atual = c.valor
                        return
                if isinstance(e, NavegadorErro):
                    await alvo.fill("")  # texto que não é opção pareceria preenchido
                raise
    c.atual = c.valor


async def _marcar_caixas(caixas, c: Campo) -> None:
    """Deixa marcadas só as opções da resposta."""
    querem = c.valor.split(formulario.SEPARADOR)
    for caixa in await caixas.all():
        marcar = await caixa.get_attribute("data-copiloto-opcao") in querem
        if await caixa.is_checked() != marcar:
            await caixa.evaluate(CLICAR)
        if await caixa.is_checked() != marcar:
            raise NavegadorErro("a opção não ficou marcada")
    c.atual = c.valor


async def _opcoes_abertas(quadro, espera: int, minimo: int = 2):
    """As opções da lista que acabou de abrir."""
    await quadro.wait_for_function(_NOVAS, arg=minimo, timeout=espera, polling=150)
    return quadro.locator('[role="option"]:visible, [data-copiloto-novo]')


async def _escolher_da_lista(quadro, alvo, c: Campo, uf: str) -> None:
    """Lista que filtra enquanto se digita: só vale a opção com o texto igual."""
    # A caixa de busca que algumas têm dentro. O input fora do Tab só guarda o valor (inHire).
    busca = alvo.locator('input:visible:not([tabindex="-1"])')
    for tentativa in range(6):  # depois de digitar, a lista demora a filtrar
        if tentativa:
            if c.tipo != "lista" or not await busca.count():
                break
            if tentativa == 1:
                await busca.first.press_sequentially(c.valor, delay=45)
            await asyncio.sleep(0.6)
        opcoes = await _opcoes_abertas(quadro, 4000, 1 if tentativa else 2)
        textos = await opcoes.all_inner_texts()
        servem = [i for i, t in enumerate(textos) if formulario.mesma_opcao(t, c.valor)]
        if len(servem) > 1:  # há cidades com o mesmo nome: a do meu estado
            servem = [i for i in servem if re.search(rf"\b{re.escape(uf)}\b", textos[i])] if uf else []
        if len(servem) == 1:
            await opcoes.nth(servem[0]).click(timeout=3000)
            return
    c.opcoes = [" ".join(t.split()) for t in textos[:30]]
    raise NavegadorErro("a lista não tem esta opção")


async def _escolher_varios(quadro, alvo, c: Campo) -> None:
    """Uma escolha por vez; a que a lista não tiver fica de fora."""
    valores = c.valor.split(formulario.SEPARADOR)
    if await alvo.evaluate("e => e.tagName === 'SELECT'"):
        await alvo.select_option(label=valores, timeout=5000)
        return
    digita = await alvo.evaluate("e => e.tagName === 'INPUT'")
    feitas = []
    if digita:  # com o cursor nele a lista já estaria aberta, e nada nela seria novo
        await alvo.blur()
        await asyncio.sleep(0.3)
    await quadro.evaluate(ANTES)
    # Na segunda volta, só o que está na lista e não entrou na primeira.
    for v in [*valores, *(v for v in valores if v in c.opcoes)]:
        if v in feitas:
            continue
        try:
            if digita:
                await alvo.click(timeout=5000)
                await alvo.fill("")
                await alvo.press_sequentially(v, delay=25)
            elif not feitas or not await quadro.evaluate(_NOVAS, 1):
                await alvo.click(timeout=5000)
            for _ in range(8):  # a busca no servidor demora: até lá a lista é a anterior
                opcoes = await _opcoes_abertas(quadro, 2500, 1)
                textos = [perfil.normalizar(t) for t in await opcoes.all_inner_texts()]
                if perfil.normalizar(v) in textos:
                    await opcoes.nth(textos.index(perfil.normalizar(v))).click(timeout=3000)
                    feitas.append(v)
                    break
                await asyncio.sleep(0.3)
        except Error:
            continue  # o site não conhece esta: vai para a próxima
    if digita:
        await alvo.fill("")
        await alvo.blur()
    elif await quadro.evaluate(_NOVAS, 1):
        await alvo.click(timeout=2000)
    if not feitas:
        raise NavegadorErro("nenhuma das opções existe na lista")
    c.valor = formulario.SEPARADOR.join(feitas)


def _em_uma_linha(texto: str, tipo: str) -> str:
    linhas = [t for x in texto.splitlines() if (t := " ".join(x.split()))]
    # Em "varios" a opção é digitada na busca: tem que ficar como está.
    return (formulario.TITULO if len(linhas) == 2 and tipo != "varios" else " ").join(linhas)


async def ler_opcoes(s: Sessao, quadro, c: Campo) -> None:
    """Abre a lista, anota as opções e fecha."""
    site = plataforma(quadro.url)
    do_site = c.tipo in sites.do_site(site, "LISTAS", ())
    if (c.tipo == "varios" or do_site) and (c.rotulo, c.secao) in s.opcoes:
        c.opcoes = s.opcoes[c.rotulo, c.secao]
        return

    alvo = quadro.locator(f'[data-copiloto="{c.id.split("-", 1)[1]}"]')
    try:
        if do_site:
            await mouse_ate(pagina_de(s), alvo)
            c.opcoes = s.opcoes[c.rotulo, c.secao] = await sites.do_site(site, "opcoes")(quadro, alvo)
            return
        await quadro.evaluate(ANTES)
        await alvo.click(timeout=3000)
        opcoes = await _opcoes_abertas(quadro, 1500)
        c.opcoes = [t for x in await opcoes.all_inner_texts() if (t := _em_uma_linha(x, c.tipo))]
        if c.tipo == "varios":
            s.opcoes[c.rotulo, c.secao] = c.opcoes
        else:
            c.opcoes = c.opcoes[:200]
        if await alvo.evaluate("e => e.tagName === 'INPUT' && !e.readOnly"):
            await alvo.blur()
            return
        # Esc numa lista que o site não declara fecharia a janelinha inteira.
        if not await alvo.get_attribute("data-copiloto-lista"):
            await alvo.press("Escape")
        if await quadro.evaluate(_NOVAS, 1):
            await alvo.click(timeout=2000)
    except Error:
        logger.info("Formulário: a lista não abriu para leitura")


async def _arquivo(s: Sessao, c: Campo) -> dict:
    """O anexo, com o nome limpo. `valor` é o id de uma vaga ou o nome de um certificado."""
    if c.valor == "foto":
        caminho, nome = formulario.FOTO, "foto.jpg"
    elif c.valor == "carta":
        caminho = formulario.carta_da_vaga(s.fatos, s.vaga)
        if caminho is None:
            raise NavegadorErro("não achei a carta desta vaga")
        nome = caminho.name
    elif c.valor.startswith("certificado:"):
        achado = perfil.arquivo_do_certificado(s.fatos, c.valor.removeprefix("certificado:"))
        if achado is None:
            raise NavegadorErro("não achei o arquivo deste certificado")
        caminho, nome = achado
    else:
        caminho, nome = await na_sessao(servico.pdf_da_vaga, c.valor)
        if len(nome) > anexos.NOME_MAX:  # sem espaço para o cargo inteiro, fica só o meu nome
            nome = pdf.nome_do_arquivo(s.fatos.perfil.nome, "")
    tipos = {".pdf": "application/pdf", ".png": "image/png"}
    return {
        "name": anexos.nome_curto(nome), "mimeType": tipos.get(caminho.suffix.lower(), "image/jpeg"),
        "buffer": await asyncio.to_thread(caminho.read_bytes),
    }
