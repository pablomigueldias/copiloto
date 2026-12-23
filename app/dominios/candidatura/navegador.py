"""O navegador que eu vejo, preenchendo o formulário da vaga.

Uma janela só, na memória da API (como a gravação da transcrição). Ele escreve
em campos e anexa arquivos. Não clica em botão nem aperta Enter: avançar, entrar
e enviar são meus. E só escreve no site do link que eu mandei; se a página levar
a outro, espera eu liberar.
"""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import zlib
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from app.core.config import DATA_DIR
from app.core.db.session import na_sessao
from app.core.llm.tipos import LLMErro
from app.core.logger import get_logger
from app.dominios.candidatura import formulario, perfil, salario, servico, vagas
from app.dominios.candidatura.formulario import Campo, plataforma

logger = get_logger(__name__)

# Fora da pasta de dados: os logins ficam no cache e não entram no backup. O nome
# vem da pasta de dados para o demo não usar os meus logins.
SESSAO = Path("~/.cache/copiloto").expanduser() / f"navegador-{'-'.join(DATA_DIR.parts[-2:])}"
LER = (Path(__file__).parent / "formulario.js").read_text(encoding="utf-8")
# A página de agora, para o Claude Code olhar comigo quando eu pedir. Só existe
# enquanto a janela está aberta, só o meu usuário lê, e a senha sai coberta.
TELA = SESSAO.with_name(f"{SESSAO.name}-tela")
SEM_JANELA = False  # os testes ligam
BLOQUEADOS = {"linkedin.com"}
INTERVALO = 1.5

# Cadastrar o que falta (experiências, formações, cursos) é o único momento em que
# clico em botão: abrir o próximo item e salvá-lo. Nada de enviar ou avançar.
ABRIR = {
    "curso": re.compile(r"^\W*(adicionar|incluir|inserir|nov[oa])\b.*(curso|certifica)", re.I),
    "exp": re.compile(r"^\W*(adicionar|incluir|inserir|nov[oa])\b.*experi", re.I),
    "form": re.compile(r"^\W*(adicionar|incluir|inserir|nov[oa])\b.*(forma[cç]|gradua)", re.I),
}
SALVAR = re.compile(
    r"^\s*(salvar|adicionar|incluir|confirmar|concluir)(\s+(curso|certifica\w*|experi\w*|forma\w*))?\s*$", re.I
)
NOME_DO_ITEM = {"curso": "curso_nome", "exp": "exp_empresa", "form": "form_instituicao"}

# O mouse do Playwright não aparece na tela: este ponto mostra onde ele está.
CURSOR = """() => {
  if (window !== top) return;
  addEventListener("mousemove", (e) => {
    let p = document.getElementById("copiloto-cursor");
    if (!p) {
      p = document.createElement("div");
      p.id = "copiloto-cursor";
      p.style.cssText = "position:fixed;z-index:2147483647;width:18px;height:18px;margin:-9px 0 0 -9px;" +
        "border-radius:50%;background:#7c5cff99;border:2px solid #7c5cff;pointer-events:none";
      document.documentElement.append(p);
    }
    p.style.left = e.clientX + "px";
    p.style.top = e.clientY + "px";
  }, true);
}"""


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
    fase: str = "abrindo"  # abrindo | login | lendo | preenchendo | esperando | parado | liberar | erro
    aviso: str = ""
    pedir_site: str = ""
    campos: list[Campo] = field(default_factory=list)
    quadros: dict[str, object] = field(default_factory=dict)
    assinatura: tuple = ()
    pausado: bool = False
    # O site limpa o campo depois de receber o arquivo: sem isto eu anexaria de novo.
    anexados: set[tuple] = field(default_factory=set)
    escrevendo: bool = False
    usados: dict = field(default_factory=dict)  # o que o site já mostra como cadastrado
    adicionar: dict[str, int] = field(default_factory=dict)  # quantos faltam, onde há "adicionar"
    icones: set[str] = field(default_factory=set)  # partes com um "+" sem texto
    opcoes: dict[tuple, list[str]] = field(default_factory=dict)  # listas grandes que já abri
    sem_resposta: set[tuple] = field(default_factory=set)  # o Claude já disse que não sabe
    escolhidos: set[tuple] = field(default_factory=set)  # campos de várias escolhas já feitos
    tentados: set[tuple] = field(default_factory=set)  # o que já comecei a cadastrar sozinho
    lote: asyncio.Task | None = None  # cadastrando todos
    tarefa: asyncio.Task | None = None
    pesquisa: asyncio.Task | None = None  # quanto pedir nesta vaga
    respostas: asyncio.Task | None = None  # o que o Claude responde por mim
    trava: asyncio.Lock = field(default_factory=asyncio.Lock)


_atual: Sessao | None = None
_abrindo = asyncio.Lock()


def validar_link(link: str | None) -> str:
    partes = urlsplit(link or "")
    if partes.scheme not in ("http", "https") or not partes.hostname:
        raise NavegadorErro("Esta vaga não tem um link válido (http ou https).")
    if plataforma(link) in BLOQUEADOS:
        raise NavegadorErro("O LinkedIn fica de fora: ele bloqueia conta que usa automação.")
    return link


async def abrir(
    link: str,
    *,
    vaga_id: str | None = None,
    plataforma_id: str | None = None,
    tamanho: tuple[int, int] = (640, 700),
) -> None:
    """Abre o link na janela. Se ela já estiver aberta, reaproveita (e os logins)."""
    global _atual
    validar_link(link)
    async with _abrindo:
        fatos = await na_sessao(perfil.carregar)
        perfil._guardar_do_texto(fatos, formulario.como_trabalho())
        vaga = await na_sessao(vagas.obter, vaga_id) if vaga_id else None
        antiga = _atual
        if antiga:
            await _parar_tarefa(antiga)
            contexto, pw = antiga.contexto, antiga.pw
        else:
            contexto, pw = await _janela(*tamanho)
        s = Sessao(
            contexto=contexto, pw=pw, vaga_id=vaga_id, plataforma_id=plataforma_id,
            liberados={plataforma(link)}, fatos=fatos, vaga=vaga,
        )
        _atual = s
        pagina = await contexto.new_page()
        for outra in contexto.pages:
            if outra is not pagina:
                await outra.close()
        s.tarefa = asyncio.create_task(_acompanhar(s, link))


async def _janela(largura: int, altura: int):
    from playwright.async_api import Error, async_playwright

    SESSAO.mkdir(parents=True, exist_ok=True, mode=0o700)
    pw = await async_playwright().start()
    try:
        contexto = await pw.chromium.launch_persistent_context(
            SESSAO, headless=SEM_JANELA, no_viewport=True, locale="pt-BR",
            args=[f"--window-position={largura},0", f"--window-size={largura},{altura}"],
        )
    except Error as e:
        await pw.stop()
        logger.warning(f"Formulário: o navegador não abriu ({e})")
        raise NavegadorErro(
            "O navegador não abriu. Confira se o Chromium está instalado "
            "(playwright install chromium) e se há uma tela disponível."
        ) from e
    await contexto.add_init_script(f"({CURSOR})()")
    contexto.on("close", lambda *_: _fechou(contexto))
    return contexto, pw


def _fechou(contexto) -> None:
    """Fechei a janela no X."""
    global _atual
    if _atual and _atual.contexto is contexto:
        s, _atual = _atual, None
        for t in (s.tarefa, s.pesquisa, s.respostas, s.lote):
            if t:
                t.cancel()
        shutil.rmtree(TELA, ignore_errors=True)
        s.fecho = asyncio.create_task(s.pw.stop())


async def _pesquisar_salario(s: Sessao) -> None:
    s.aviso = "Pesquisando quanto pedir nesta vaga. O campo de salário é preenchido em seguida."
    try:
        s.vaga.salario_json = await salario.pesquisar(s.vaga.id)
        s.aviso = ""
        async with s.trava:
            for c in s.campos:
                if c.chave == "salario" and not c.atual and c.situacao == "perguntar":
                    formulario.decidir(c, fatos=s.fatos, vaga=s.vaga, respostas={})
                    if c.situacao == "pronto":
                        await _escrever(s, c, depois="conferir")
    except (salario.SemDados, LLMErro) as e:
        logger.info(f"Formulário: sem salário pesquisado ({type(e).__name__})")
        s.aviso = "Não achei quanto pedir nesta vaga. Responda o campo de salário."


def _pergunta(c: Campo) -> tuple:
    return c.rotulo, c.secao, c.dado, tuple(c.opcoes)


async def _responder_por_mim(s: Sessao, campos: list[Campo], assinatura: tuple) -> None:
    """Fora da trava: enquanto o Claude escreve, eu continuo usando a tela."""
    s.escrevendo = True
    try:
        prontas = await formulario.responder(campos, fatos=s.fatos, vaga=s.vaga)
    except LLMErro as e:
        logger.warning(f"Formulário: o Claude não respondeu as perguntas ({type(e).__name__})")
        return
    finally:
        s.escrevendo = False
    async with s.trava:
        if s.assinatura != assinatura:
            return
        _atualizar(s, (await _ler(s))[0])
        s.sem_resposta |= {_pergunta(c) for c in campos if c.id not in prontas}
        for c in campos:
            # O que eu escrevi nesse meio-tempo vale mais.
            if c.id in prontas and c.situacao in ("perguntar", "falhou") and not c.atual:
                if s.pausado:
                    return
                c.valor, c.avisos = prontas[c.id]
                c.origem = "Claude"
                await _escrever(s, c, depois="conferir")


async def _parar_tarefa(s: Sessao) -> None:
    for t in (s.pesquisa, s.respostas, s.lote):
        if t:
            t.cancel()
    if s.tarefa:
        s.tarefa.cancel()
        await asyncio.gather(s.tarefa, return_exceptions=True)


async def fechar() -> None:
    global _atual
    s, _atual = _atual, None
    if s:
        await _parar_tarefa(s)
        await s.contexto.close()
        await s.pw.stop()
        shutil.rmtree(TELA, ignore_errors=True)


def _sessao() -> Sessao:
    if _atual is None:
        raise NavegadorErro("A janela da vaga não está aberta.")
    return _atual


def _pagina(s: Sessao):
    # A última aba: "Candidatar-se" costuma abrir uma nova.
    if not s.contexto.pages:
        raise NavegadorErro("A janela da vaga foi fechada.")
    return s.contexto.pages[-1]


async def _acompanhar(s: Sessao, link: str) -> None:
    """Enquanto eu navego, lê cada tela nova e escreve o que já sabe."""
    from playwright.async_api import Error

    try:
        await _pagina(s).goto(link, wait_until="domcontentloaded", timeout=45_000)
    except Error as e:
        s.aviso = "A página não abriu. Confira o link ou recarregue na janela."
        logger.warning(f"Formulário: {plataforma(link)} não abriu ({e})")
    while True:
        try:
            if not s.pausado:
                async with s.trava:
                    await _passo(s)
                    await _fotografar(s)
        except (Error, NavegadorErro):
            pass  # a página navegou no meio da leitura: a próxima volta lê a nova
        except Exception:
            logger.exception("Formulário: falha ao ler a página")
            s.fase, s.aviso = "erro", "Não consegui ler esta página. Preencha à mão ou siga em frente."
        await asyncio.sleep(INTERVALO)


async def _fotografar(s: Sessao) -> None:
    pagina = _pagina(s)
    foto = await pagina.screenshot(
        caret="initial", timeout=5000, mask=[pagina.locator('input[type="password"]')]
    )
    TELA.mkdir(parents=True, exist_ok=True, mode=0o700)
    (TELA / "pagina.png").write_bytes(foto)
    (TELA / "campos.json").write_text(json.dumps(estado(), ensure_ascii=False, indent=1), encoding="utf-8")


async def _ler(s: Sessao) -> tuple[list[Campo], dict[str, object], bool, str, str]:
    """Os campos liberados; se é tela de login; e, se houver, o site que falta liberar; e o texto."""
    texto, campos, quadros, senha, barrado, vistos = "", [], {}, False, "", 0
    pagina = _pagina(s)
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
        texto += lido["texto"]
        s.icones |= set(lido["adicionar"])
        for c in lido["campos"]:
            c["id"] = f"{i}-{c['id']}"
            campos.append(Campo(**c))
            quadros[c["id"]] = quadro
    # Cadastro também tem senha: só é login se quase não houver outro campo.
    return campos, quadros, senha and vistos <= 2, barrado, texto


async def _passo(s: Sessao) -> None:
    campos, quadros, login, barrado, texto = await _ler(s)
    s.pedir_site = barrado
    if login:
        s.fase, s.campos, s.assinatura = "login", [], ()
        return
    if barrado and not campos:
        s.fase, s.campos, s.assinatura = "liberar", [], ()
        return
    usados = formulario.ja_na_pagina(s.fatos, texto)
    s.usados = usados
    linhas = [x.strip() for x in texto.splitlines()]
    s.adicionar = {
        k: n for k, padrao in ABRIR.items()
        if (n := formulario.quantos_faltam(s.fatos, k, usados))
        and (k in s.icones or any(padrao.search(x) for x in linhas))
    }
    # Entra na assinatura: o site pode reusar o mesmo formulário para o próximo item.
    assinatura = (_pagina(s).url, str(usados), tuple((c.id, c.rotulo, tuple(c.opcoes)) for c in campos))
    if assinatura == s.assinatura:
        _atualizar(s, campos)
        return
    s.fase = "lendo"
    await formulario.resolver(campos, site=plataforma(_pagina(s).url), fatos=s.fatos, vaga=s.vaga, usados=usados,
                              ler_opcoes=lambda c: _ler_opcoes(s, quadros[c.id], c))
    s.campos, s.quadros, s.assinatura = campos, quadros, assinatura
    if s.vaga and not s.vaga.salario_json and not s.pesquisa and any(
        c.chave == "salario" and not c.atual for c in campos
    ):
        s.pesquisa = asyncio.create_task(_pesquisar_salario(s))
    s.fase = "preenchendo"
    for c in campos:
        if s.pausado:
            break
        if c.situacao == "pronto" and (_pagina(s).url, c.rotulo, c.valor) in s.anexados:
            c.situacao, c.atual = "preenchido", "anexado"
        elif c.tipo == "varios" and not c.atual and (_pagina(s).url, c.rotulo) in s.escolhidos:
            # O site mostra as escolhas longe do campo, que volta a ficar vazio.
            c.situacao, c.atual = "preenchido", "já escolhidas"
        elif c.situacao == "pronto":
            await _escrever(s, c)
    s.fase = "parado" if s.pausado else "esperando"
    faltam = [c for c in campos if formulario.da_para_responder(c) and _pergunta(c) not in s.sem_resposta]
    if s.respostas:
        s.respostas.cancel()
    if faltam and not s.pausado:
        s.respostas = asyncio.create_task(_responder_por_mim(s, faltam, assinatura))
    if not s.pausado and not (s.lote and not s.lote.done()):
        for k in ("exp", "form", "curso"):
            chave = (_pagina(s).url, k)
            # Uma vez por página: se eu parar no meio ou apagar um item, não insisto.
            if s.adicionar.get(k) and chave not in s.tentados and not formulario.talvez_repetido(s.fatos, k, usados, texto):
                s.tentados.add(chave)
                s.lote = asyncio.create_task(_cadastrar_todos(s, k))
                break
    if campos:
        # Guarda as últimas telas de cada site (até 10): a janela fecha antes de eu ver o que faltou.
        vaga_na_fila = zlib.crc32("".join(c.rotulo for c in campos).encode()) % 10
        await guardar_estrutura(f"{plataforma(_pagina(s).url)}-tela{vaga_na_fila}.html")


def _atualizar(s: Sessao, lidos: list[Campo]) -> None:
    """O que eu escrevi na própria janela deixa de ser pergunta no painel."""
    agora = {c.id: c.atual for c in lidos}
    for c in s.campos:
        c.atual = agora.get(c.id, c.atual)
        if c.id in agora and c.atual and c.situacao in ("perguntar", "falhou"):
            c.situacao = "preenchido"
    s.fase = "esperando"


async def _escrever(s: Sessao, c: Campo, *, depois: str = "preenchido") -> None:
    from playwright.async_api import Error

    try:
        await _no_campo(s, c)
        c.situacao = depois
    except (Error, NavegadorErro, servico.SemCurriculo) as e:
        logger.info(f"Formulário: campo do tipo {c.tipo} não aceitou ({type(e).__name__})")
        c.situacao = "falhou"


async def _no_campo(s: Sessao, c: Campo) -> None:
    quadro, pagina = s.quadros[c.id], _pagina(s)
    n = c.id.split("-", 1)[1]
    alvo = quadro.locator(f'[data-copiloto="{n}"]')
    if c.tipo == "file":
        await alvo.set_input_files(await _arquivo(s, c), timeout=8000)
        c.atual = c.atual or "anexado"
        s.anexados.add((pagina.url, c.rotulo, c.valor))
        return
    if c.tipo == "radio":
        opcoes = quadro.locator(f'[data-copiloto-grupo="{n}"]')
        for i in range(await opcoes.count()):
            if await opcoes.nth(i).get_attribute("data-copiloto-opcao") == c.valor:
                alvo = opcoes.nth(i)
                break
        else:
            raise NavegadorErro("opção não encontrada")
    await _mouse_ate(pagina, alvo)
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
            await alvo.evaluate("e => (e.checkVisibility() && e.getBoundingClientRect().width > 1 ? e : e.labels[0]).click()")
        if await alvo.is_checked() != marcar:
            raise NavegadorErro("a opção não ficou marcada")
    elif c.tipo == "varios":
        await _escolher_varios(quadro, alvo, c)
        s.escolhidos.add((pagina.url, c.rotulo))
    elif c.tipo == "lista":
        await quadro.evaluate(ANTES)
        await alvo.click(timeout=5000)
        await _escolher_da_lista(quadro, c)
    elif c.tipo == "select":
        await alvo.select_option(label=c.valor, timeout=5000)
    elif c.tipo in ("date", "month", "time", "number", "range", "color"):
        await alvo.fill(c.valor, timeout=5000)
    else:
        await alvo.click(timeout=5000)
        await alvo.fill("", timeout=5000)
        await quadro.evaluate(ANTES)
        if len(c.valor) > 200:
            await alvo.fill(c.valor)
        else:
            await alvo.press_sequentially(c.valor, delay=25)
        if re.fullmatch(r"[\d/]+", c.valor) and c.chave.endswith(("_inicio", "_fim", "_ano")):
            # O campo só de ano corta "12/2026" em "1220": melhor vazio do que errado.
            ficou = await alvo.input_value()
            if re.sub(r"\D", "", ficou) != re.sub(r"\D", "", c.valor):
                await alvo.fill("")
                raise NavegadorErro("o campo cortou a data")
        if c.tipo == "combo":
            await _escolher_da_lista(quadro, c)
    c.atual = c.valor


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


async def _opcoes_abertas(quadro, espera: int, minimo: int = 2):
    """As opções da lista que acabou de abrir."""
    await quadro.wait_for_function(_NOVAS, arg=minimo, timeout=espera, polling=150)
    return quadro.locator('[role="option"]:visible, [data-copiloto-novo]')


async def _escolher_da_lista(quadro, c: Campo) -> None:
    """Lista que filtra enquanto se digita: só vale a opção com o texto igual."""
    opcoes = await _opcoes_abertas(quadro, 4000)
    alvo = perfil.normalizar(c.valor)
    textos = await opcoes.all_inner_texts()
    for i, t in enumerate(textos):
        # "Campinas - SP" serve para "Campinas".
        if perfil.normalizar(t) == alvo or perfil.normalizar(t).startswith((f"{alvo} -", f"{alvo}/")):
            await opcoes.nth(i).click(timeout=3000)
            return
    c.opcoes = [" ".join(t.split()) for t in textos[:30]]
    raise NavegadorErro("a lista não tem esta opção")


async def _escolher_varios(quadro, alvo, c: Campo) -> None:
    """Uma escolha por vez; a que a lista não tiver fica de fora."""
    from playwright.async_api import Error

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
    for v in valores:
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


async def _ler_opcoes(s: Sessao, quadro, c: Campo) -> None:
    """Abre a lista, anota as opções e fecha."""
    from playwright.async_api import Error

    if c.tipo == "varios" and (c.rotulo, c.secao) in s.opcoes:
        c.opcoes = s.opcoes[c.rotulo, c.secao]
        return

    alvo = quadro.locator(f'[data-copiloto="{c.id.split("-", 1)[1]}"]')
    try:
        await quadro.evaluate(ANTES)
        await alvo.click(timeout=3000)
        opcoes = await _opcoes_abertas(quadro, 1500)
        c.opcoes = [t for x in await opcoes.all_inner_texts() if (t := " ".join(x.split()))]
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


async def _mouse_ate(pagina, alvo) -> None:
    await alvo.scroll_into_view_if_needed(timeout=5000)
    if caixa := await alvo.bounding_box():
        await pagina.mouse.move(
            caixa["x"] + min(caixa["width"] / 2, 60), caixa["y"] + caixa["height"] / 2, steps=12
        )


async def _arquivo(s: Sessao, c: Campo) -> dict:
    """O anexo, com o nome limpo. `valor` é o id de uma vaga ou o nome de um certificado."""
    if c.valor == "foto":
        caminho, nome = formulario.FOTO, "foto.jpg"
    elif c.valor.startswith("certificado:"):
        achado = perfil.arquivo_do_certificado(s.fatos, c.valor.removeprefix("certificado:"))
        if achado is None:
            raise NavegadorErro("não achei o arquivo deste certificado")
        caminho, nome = achado
    else:
        caminho, nome = await na_sessao(servico.pdf_da_vaga, c.valor)
    tipos = {".pdf": "application/pdf", ".png": "image/png"}
    return {
        "name": nome, "mimeType": tipos.get(caminho.suffix.lower(), "image/jpeg"),
        "buffer": await asyncio.to_thread(caminho.read_bytes),
    }


async def responder(campo_id: str, valor: str, *, guardar: bool) -> None:
    """Escreve a minha resposta no campo e, se eu pedir, lembra dela."""
    s = _sessao()
    async with s.trava:
        c = next((c for c in s.campos if c.id == campo_id), None)
        if c is None:
            raise NavegadorErro("A página mudou. Veja os campos de novo.")
        if c.opcoes and c.tipo not in ("combo", "lista", "varios") and valor not in c.opcoes:
            raise NavegadorErro("Escolha uma das opções do campo.")
        c.valor = valor if (c.opcoes and c.tipo != "varios") or c.tipo == "file" else formulario.no_formato(c, valor)
        if not c.valor:
            raise NavegadorErro("O campo pede uma data no formato dd/mm/aaaa.")
        await _escrever(s, c)
    if c.situacao == "falhou":
        raise NavegadorErro("O campo não aceitou. Preencha direto na janela.")
    # Resposta aberta e salário mudam de vaga para vaga: não viram padrão.
    if guardar and c.tipo != "file" and c.chave not in ("aberta", "salario"):
        await na_sessao(formulario.guardar_resposta, c.rotulo, valor)


async def rascunho(campo_id: str) -> tuple[str, list[str]]:
    s = _sessao()
    c = next((c for c in s.campos if c.id == campo_id), None)
    if c is None:
        raise NavegadorErro("A página mudou. Veja os campos de novo.")
    return await formulario.rascunho(c.rotulo, fatos=s.fatos, vaga=s.vaga)


ESTRUTURA = """() => {
  const c = document.body.cloneNode(true);
  c.querySelectorAll("script,style,svg,img,video,noscript").forEach((e) => e.remove());
  c.querySelectorAll("input,textarea,[contenteditable]").forEach((e) => {
    if (!["radio", "checkbox"].includes(e.type)) e.removeAttribute("value");
    if (e.tagName !== "INPUT") e.textContent = "";
  });
  return c.innerHTML;
}"""


async def guardar_estrutura(nome: str = "") -> None:
    """A página como o leitor a vê, sem o que foi digitado, para consertar o leitor."""
    s = _sessao()
    partes = []
    for q in _pagina(s).frames:
        if plataforma(q.url) in s.liberados:
            partes.append(f"<!-- {plataforma(q.url)} -->\n{await q.evaluate(ESTRUTURA)}")
    partes += [f"<!-- lido: {c.tipo} | {c.rotulo} | {c.chave} | {c.situacao} -->" for c in s.campos]
    pasta = DATA_DIR / "formularios"
    pasta.mkdir(parents=True, exist_ok=True)
    nome = nome or f"{plataforma(_pagina(s).url)}-{datetime.now():%Y%m%d-%H%M%S}.html"
    await asyncio.to_thread((pasta / nome).write_text, "\n".join(partes), encoding="utf-8")


def cadastrar_todos(prefixo: str) -> None:
    s = _sessao()
    if not s.adicionar.get(prefixo):
        raise NavegadorErro("Não achei o botão de adicionar nesta página.")
    if s.lote and not s.lote.done():
        raise NavegadorErro("Já estou cadastrando.")
    s.lote = asyncio.create_task(_cadastrar_todos(s, prefixo))


async def _cadastrar_todos(s: Sessao, prefixo: str) -> None:
    from playwright.async_api import Error

    feitos = 0
    try:
        while nome := formulario.proximo(s.fatos, prefixo, s.usados):
            s.aviso = f"Cadastrando: {nome} (faltam {formulario.quantos_faltam(s.fatos, prefixo, s.usados)})"
            campo = await _formulario_aberto(s, prefixo, nome)
            await _clicar_salvar(s, campo)
            await _ate(s, lambda: formulario.proximo(s.fatos, prefixo, s.usados) != nome,
                       f"O site não mostrou '{nome}' como salvo. Veja se falta um campo obrigatório nele.")
            feitos += 1
        s.aviso = f"Pronto: cadastrei {feitos}. Confira a lista antes de avançar."
        s.assinatura = ()  # lê a página de novo e passa para a próxima parte
    except NavegadorErro as e:
        s.aviso = f"Parei depois de {feitos}. {e}"
    except Error as e:
        logger.warning(f"Formulário: parei de cadastrar ({type(e).__name__})")
        s.aviso = f"Parei depois de {feitos}: o site não respondeu ao clique."


async def _ate(s: Sessao, pronto, erro: str, segundos: int = 20) -> None:
    """Espera o acompanhamento ler a página de novo e a condição valer."""
    for _ in range(int(segundos / INTERVALO)):
        if s.pausado:
            raise NavegadorErro("Você pausou.")
        if pronto():
            return
        await asyncio.sleep(INTERVALO)
    raise NavegadorErro(erro)


async def _formulario_aberto(s: Sessao, prefixo: str, nome: str) -> Campo:
    """Abre o formulário do próximo item, se preciso, e espera ele ser preenchido."""
    def achar() -> Campo | None:
        return next((c for c in s.campos if c.chave == NOME_DO_ITEM[prefixo] and c.valor == nome
                     and c.situacao == "preenchido"), None)

    if not achar():
        async with s.trava:
            for quadro in _pagina(s).frames:
                if plataforma(quadro.url) not in s.liberados:
                    continue
                botao = quadro.get_by_text(ABRIR[prefixo]).locator("visible=true").last
                if not await botao.count():
                    botao = quadro.locator(f'[data-copiloto-adicionar="{prefixo}"]')
                if await botao.count():
                    await _mouse_ate(_pagina(s), botao)
                    await botao.click(timeout=5000)
                    break
    await _ate(s, lambda: achar() and s.fase == "esperando", f"O formulário de '{nome}' não abriu ou não aceitou o nome.")
    # O nível ou outra escolha pode estar com o Claude: salvar antes deixaria vazio.
    await _ate(s, lambda: not s.respostas or s.respostas.done(), "O Claude demorou demais para responder.", 120)
    faltou = [c.rotulo for c in s.campos if c.obrigatorio and not c.atual and c.secao == achar().secao]
    if faltou:
        raise NavegadorErro(f"Em '{nome}', preencha: {', '.join(faltou)}. Salve e me peça de novo.")
    return achar()


async def _clicar_salvar(s: Sessao, campo: Campo) -> None:
    """O "Salvar" do mesmo formulário: o mais próximo do campo do nome."""
    async with s.trava:
        alvo = s.quadros[campo.id].locator(f'[data-copiloto="{campo.id.split("-", 1)[1]}"]')
        for nivel in range(1, 12):
            botao = alvo.locator(f"xpath=ancestor::*[{nivel}]").get_by_role("button", name=SALVAR).locator("visible=true")
            if await botao.count():
                await _mouse_ate(_pagina(s), botao.last)
                await botao.last.click(timeout=5000)
                return
    raise NavegadorErro("Não achei o botão de salvar deste formulário. Salve você e me peça de novo.")


def pausar(pausado: bool) -> None:
    s = _sessao()
    s.pausado = pausado
    s.fase = "parado" if pausado else "esperando"
    if not pausado:
        s.assinatura = ()


def liberar(site: str) -> None:
    s = _sessao()
    if site != s.pedir_site or site in BLOQUEADOS:
        raise NavegadorErro("Este site não está na janela agora.")
    s.liberados.add(site)
    s.assinatura = ()


def estado() -> dict:
    s = _atual
    if s is None:
        return {"aberto": False, "fase": "fechado", "campos": []}
    url = s.contexto.pages[-1].url if s.contexto.pages else ""
    return {
        "aberto": True, "fase": s.fase, "aviso": s.aviso, "url": url,
        "pedir_site": s.pedir_site, "pausado": s.pausado, "escrevendo": s.escrevendo,
        "adicionar": {} if s.lote and not s.lote.done() else s.adicionar,
        "vaga_id": s.vaga_id, "plataforma_id": s.plataforma_id,
        "campos": [asdict(c) for c in s.campos if c.situacao != "ignorado"],
    }
