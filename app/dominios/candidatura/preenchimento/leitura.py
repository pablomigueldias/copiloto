"""Lê os campos da página e acompanha o que muda nela."""
from __future__ import annotations

import asyncio
from pathlib import Path

from app.dominios.candidatura.preenchimento import formulario, sites
from app.dominios.candidatura.preenchimento.regras import Campo, plataforma
from app.dominios.candidatura.preenchimento.sessao import (
    Sessao,
    agindo,
    ceder,
    dono_mexendo,
    mouse_ate,
    pagina_de,
)

LER = (Path(__file__).parent / "leitura.js").read_text(encoding="utf-8")
ESTRUTURA = """() => {
  const c = document.body.cloneNode(true);
  c.querySelectorAll("script,style,svg,img,video,noscript").forEach((e) => e.remove());
  c.querySelectorAll("input,textarea,[contenteditable]").forEach((e) => {
    if (!["radio", "checkbox"].includes(e.type)) e.removeAttribute("value");
    if (e.tagName !== "INPUT") e.textContent = "";
  });
  return c.innerHTML;
}"""


async def ler(s: Sessao) -> tuple[list[Campo], dict[str, object], bool, str, str]:
    """Os campos liberados; se é tela de login; e, se houver, o site que falta liberar; e o texto."""
    texto, campos, quadros, senha, barrado, vistos = "", [], {}, False, "", 0
    pagina = pagina_de(s)
    s.icones = set()
    for i, quadro in enumerate(pagina.frames):
        if not quadro.url.startswith("http"):
            continue
        lido = await quadro.evaluate(LER)
        senha = senha or lido["senha"]
        vistos += len(lido["campos"])
        site = plataforma(quadro.url)
        if site not in s.liberados:
            # Quadro de anúncio ou captcha tem um campo ou outro; formulário tem mais.
            if len(lido["campos"]) > 2 or (quadro is pagina.main_frame and lido["campos"]):
                barrado = barrado or site
            continue
        if do_site := sites.do_site(site):
            lido["campos"] = do_site.arrumar(await quadro.evaluate(do_site.CAMPOS) + lido["campos"], s.fatos)
        texto += lido["texto"]
        s.icones |= set(lido["adicionar"])
        for c in lido["campos"]:
            c["id"] = f"{i}-{c['id']}"
            campos.append(Campo(**c))
            quadros[c["id"]] = quadro
    # Cadastro também tem senha: só é login se quase não houver outro campo.
    return campos, quadros, senha and vistos <= 2, barrado, texto


async def preparar(s: Sessao) -> None:
    """O que este site precisa que eu abra antes de ler. Uma vez cada: se o dono fechar, fica fechado."""
    for quadro in pagina_de(s).frames:
        site = plataforma(quadro.url)
        if site not in s.liberados or not (do_site := sites.do_site(site)):
            continue
        faltam = {k: formulario.quantos_faltam(s.fatos, k, {k: []}) for k in ("exp", "form")}
        ids = await quadro.evaluate(do_site.A_CLICAR, faltam)
        novos = [i for i in ids if (pagina_de(s).url, i) not in s.tentados]
        s.tentados |= {(pagina_de(s).url, i) for i in novos}
        for i in novos:
            await ceder(s)
            async with agindo(s):
                botao = quadro.locator(f'[id="{i}"]')
                await mouse_ate(pagina_de(s), botao)
                await botao.click(timeout=5000)
                await asyncio.sleep(0.5)


async def proxima_aba(s: Sessao) -> None:
    """Uma vez por página: se o dono voltar para a aba anterior, fica nela."""
    pagina = pagina_de(s)
    site, chave = plataforma(pagina.url), (pagina.url, "aba")
    if s.fase != "esperando" or s.pausado or site not in s.liberados or chave in s.tentados:
        return
    if not (seletor := sites.PROXIMA_ABA.get(site)) or (s.respostas and not s.respostas.done()):
        return
    aba = pagina.locator(seletor)
    if not await aba.count() or await dono_mexendo(s):
        return
    s.tentados.add(chave)
    async with agindo(s):
        await mouse_ate(pagina, aba.first)
        await aba.first.click(timeout=5000)


def esvaziou(s: Sessao, lidos: list[Campo]) -> bool:
    return any(
        c.id != novo.id and c.situacao == "preenchido" and c.atual and not novo.atual and c.tipo not in ("file", "varios")
        for c, novo in zip(s.campos, lidos, strict=False)
    )


def reencontrar(s: Sessao, lidos: list[Campo], quadros: dict[str, object]) -> None:
    """O site recriou os campos: os mesmos, na mesma ordem, com outros ids."""
    if [c.rotulo for c in s.campos] == [c.rotulo for c in lidos]:
        for c, novo in zip(s.campos, lidos, strict=True):
            c.id = novo.id
        s.quadros = quadros


def atualizar(s: Sessao, lidos: list[Campo], quadros: dict[str, object]) -> None:
    """O que eu escrevi na própria janela deixa de ser pergunta no painel."""
    reencontrar(s, lidos, quadros)
    agora = {c.id: c.atual for c in lidos}
    for c in s.campos:
        c.atual = agora.get(c.id, c.atual)
        if c.id in agora and c.atual and c.situacao in ("pronto", "perguntar", "falhou"):
            c.situacao = "preenchido"
    s.fase = "esperando"
