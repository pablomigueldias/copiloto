"""O navegador que eu vejo, preenchendo o formulário da vaga.

Com `CHROME_PERFIL` no `.env`, é uma aba nova do meu Chrome; sem ele, uma janela
própria. No meu Chrome só leio e fecho as abas que abri (`Sessao.abas`).

Uma janela só, na memória da API (como a gravação da transcrição). Ele escreve
em campos e anexa arquivos. Fora abrir seção, anexo e linha nova, não clica em
botão nem aperta Enter: avançar, entrar e enviar são meus. E só escreve no site do
link que eu mandei; se a página levar a outro, espera eu liberar.
"""
from __future__ import annotations

import asyncio
import json
import shutil
import zlib
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from app.core.config import DATA_DIR, settings
from app.core.db.session import na_sessao
from app.core.llm.tipos import LLMErro
from app.core.logger import get_logger
from app.dominios.candidatura import perfil, salario, vagas
from app.dominios.candidatura.preenchimento import (
    cadastro,
    conexao,
    formulario,
    respostas,
    sessao,
    sites,
)
from app.dominios.candidatura.preenchimento.escrita import escrever, ler_opcoes
from app.dominios.candidatura.preenchimento.leitura import (
    ESTRUTURA,
    atualizar,
    esvaziou,
    ler,
    preparar,
    proxima_aba,
)
from app.dominios.candidatura.preenchimento.regras import Campo, chave_por_regra, plataforma
from app.dominios.candidatura.preenchimento.sessao import (
    Error,
    NavegadorErro,
    Sessao,
    agindo,
    ceder,
    dono_mexendo,
    pagina_de,
)

logger = get_logger(__name__)


# A página de agora, para o Claude Code olhar comigo quando eu pedir. Só existe
# enquanto a janela está aberta, só o meu usuário lê, e a senha sai coberta.
TELA = conexao.SESSAO.with_name(f"{conexao.SESSAO.name}-tela")
BLOQUEADOS = {"linkedin.com"}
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
        perfil._guardar_do_texto(fatos, respostas.como_trabalho())
        vaga = await na_sessao(vagas.obter, vaga_id) if vaga_id else None
        antiga = _atual
        if antiga:
            await _parar_tarefa(antiga)
            contexto, pw, sobras = antiga.contexto, antiga.pw, list(antiga.abas)
        elif settings.chrome_perfil:
            contexto, pw = await conexao.meu_chrome(Path(settings.chrome_perfil).expanduser(), _fechou)
            sobras = []
        else:
            contexto, pw = await conexao.janela(*tamanho, _fechou)
            sobras = list(contexto.pages)
        s = Sessao(
            contexto=contexto, pw=pw, vaga_id=vaga_id, plataforma_id=plataforma_id,
            liberados={plataforma(link)}, fatos=fatos, vaga=vaga,
        )
        _atual = s
        pagina = await contexto.new_page()
        _adotar(s, pagina)
        if settings.chrome_perfil:  # no contexto, o ponto apareceria em todas as minhas abas
            await pagina.add_init_script(f"({conexao.CURSOR})()")
        for outra in sobras:
            await outra.close()
        s.tarefa = asyncio.create_task(_acompanhar(s, link))


def _adotar(s: Sessao, pagina) -> None:
    """A aba que abri e as que ela abrir ("Candidatar-se" costuma abrir outra)."""
    def fechou(*_) -> None:
        s.abas.remove(pagina)
        if not s.abas and _atual is s:
            s.fecho = asyncio.create_task(fechar())

    s.abas.append(pagina)
    pagina.on("close", fechou)
    pagina.on("popup", lambda nova: _adotar(s, nova))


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
                        await escrever(s, c, depois="conferir")
    except (salario.SemDados, LLMErro) as e:
        logger.info(f"Formulário: sem salário pesquisado ({type(e).__name__})")
        s.aviso = "Não achei quanto pedir nesta vaga. Responda o campo de salário."


def _pergunta(c: Campo) -> tuple:
    return c.rotulo, c.secao, c.dado, tuple(c.opcoes)


async def _responder_por_mim(s: Sessao, campos: list[Campo], assinatura: tuple) -> None:
    """Fora da trava: enquanto o Claude escreve, eu continuo usando a tela."""
    s.escrevendo = True
    # Cópias: o id de um campo muda se o site o recriar enquanto o Claude escreve.
    perguntas = [replace(c) for c in campos]
    try:
        prontas = await respostas.responder(perguntas, fatos=s.fatos, vaga=s.vaga)
    except LLMErro as e:
        logger.warning(f"Formulário: o Claude não respondeu as perguntas ({type(e).__name__})")
        return
    finally:
        s.escrevendo = False
    async with s.trava:
        if s.assinatura != assinatura:
            return
        await ceder(s)
        atualizar(s, *(await ler(s))[:2])
        s.sem_resposta |= {_pergunta(c) for c in perguntas if c.id not in prontas}
        for c, p in zip(campos, perguntas, strict=True):
            if await ceder(s):
                atualizar(s, *(await ler(s))[:2])
            # O que eu escrevi nesse meio-tempo vale mais.
            if p.id in prontas and c.situacao in ("perguntar", "falhou") and not c.atual:
                if s.pausado:
                    return
                c.valor, c.avisos = prontas[p.id]
                c.origem = "Claude"
                await escrever(s, c, depois="conferir")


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
        if settings.chrome_perfil:
            for aba in list(s.abas):
                await aba.close()
            await s.contexto.browser.close()  # só desliga: o meu Chrome continua aberto
        else:
            await s.contexto.close()
        await s.pw.stop()
        shutil.rmtree(TELA, ignore_errors=True)


def _sessao() -> Sessao:
    if _atual is None:
        raise NavegadorErro("A janela da vaga não está aberta.")
    return _atual


async def _acompanhar(s: Sessao, link: str) -> None:
    """Enquanto eu navego, lê cada tela nova e escreve o que já sabe."""
    try:
        await pagina_de(s).goto(link, wait_until="domcontentloaded", timeout=45_000)
    except Error as e:
        s.aviso = "A página não abriu. Confira o link ou recarregue na janela."
        logger.warning(f"Formulário: {plataforma(link)} não abriu ({e})")
    while True:
        try:
            if not s.pausado:
                async with s.trava:
                    if s.fase not in ("login", "liberar") and await dono_mexendo(s):
                        s.fase = "sua_vez"  # nem leio nem fotografo: a página é dele
                    else:
                        await _passo(s)
                        await proxima_aba(s)
                        await _fotografar(s)
        except (Error, NavegadorErro):
            pass  # a página navegou no meio da leitura: a próxima volta lê a nova
        except Exception:
            logger.exception("Formulário: falha ao ler a página")
            s.fase, s.aviso = "erro", "Não consegui ler esta página. Preencha à mão ou siga em frente."
        await asyncio.sleep(sessao.INTERVALO)


async def _fotografar(s: Sessao) -> None:
    pagina = pagina_de(s)
    foto = await pagina.screenshot(
        caret="initial", timeout=5000, mask=[pagina.locator('input[type="password"]')]
    )
    TELA.mkdir(parents=True, exist_ok=True, mode=0o700)
    (TELA / "pagina.png").write_bytes(foto)
    (TELA / "campos.json").write_text(json.dumps(estado(), ensure_ascii=False, indent=1), encoding="utf-8")


async def _passo(s: Sessao) -> None:
    await preparar(s)
    campos, quadros, login, barrado, texto = await ler(s)
    s.pedir_site = barrado
    if login:
        s.fase, s.campos, s.assinatura = "login", [], ()
        return
    if barrado and not campos:
        s.fase, s.campos, s.assinatura = "liberar", [], ()
        return
    url = pagina_de(s).url
    if sites.do_site(plataforma(url), "CURRICULO_PRIMEIRO") and s.vaga and s.vaga.curriculo_json and (url, "curriculo") not in s.tentados:
        # O currículo entra sozinho e primeiro: depois dele o site recria a página.
        s.tentados.add((url, "curriculo"))
        campos = [c for c in campos if chave_por_regra(c) == "curriculo" and not c.atual] or campos
    usados = cadastro.conferir_listas(s, texto, campos)
    # Entra na assinatura: o site pode reusar o mesmo formulário para o próximo item.
    assinatura = (pagina_de(s).url, str(usados), tuple((c.id.split("-")[0], c.rotulo, tuple(c.opcoes)) for c in campos))
    # O id não entra: há site (Workday) que recria os campos a cada escrita. Campo recriado e
    # vazio é outra história: aí o formulário é mesmo outro.
    if assinatura == s.assinatura and not esvaziou(s, campos):
        atualizar(s, campos, quadros)
        if any(c.situacao == "pronto" for c in s.campos):  # parei no meio para dar a vez
            await _preencher(s)
        return
    s.fase = "lendo"

    async def abrir_lista(c: Campo) -> None:
        await ceder(s)
        s.fase, s.aviso = "lendo", f"Lendo as opções de: {c.rotulo[:80]}"
        async with agindo(s):
            await ler_opcoes(s, quadros[c.id], c)
        s.aviso = ""

    await formulario.resolver(campos, site=plataforma(pagina_de(s).url), fatos=s.fatos, vaga=s.vaga, usados=usados,
                              ler_opcoes=abrir_lista)
    s.campos, s.quadros, s.assinatura = campos, quadros, assinatura
    if s.vaga and not s.vaga.salario_json and not s.pesquisa and any(
        c.chave == "salario" and not c.atual for c in campos
    ):
        s.pesquisa = asyncio.create_task(_pesquisar_salario(s))
    await _preencher(s)


async def _preencher(s: Sessao) -> None:
    """Escreve o que está pronto. Se o dono mexer, paro, e a próxima volta continua daqui."""
    campos, usados, assinatura = s.campos, s.usados, s.assinatura
    s.fase = "preenchendo"
    for c in campos:
        if s.pausado:
            break
        if c.situacao == "pronto" and await dono_mexendo(s):
            s.fase = "sua_vez"
            return
        tentativa = (pagina_de(s).url, c.rotulo, c.secao, c.valor, str(usados))
        if c.situacao == "pronto" and s.anexados & {(pagina_de(s).url, r, c.valor) for r in (c.rotulo, "")}:
            c.situacao, c.atual = "preenchido", "anexado"
        elif c.tipo == "varios" and not c.atual and (pagina_de(s).url, c.rotulo) in s.escolhidos:
            # O site mostra as escolhas longe do campo, que volta a ficar vazio.
            c.situacao, c.atual = "preenchido", "já escolhidas"
        elif c.situacao == "pronto" and tentativa in s.falharam:
            c.situacao = "falhou"
        elif c.situacao == "pronto":
            await escrever(s, c)
            await asyncio.sleep(sessao.PAUSA)
            if c.situacao == "falhou":
                s.falharam.add(tentativa)
    s.fase = "parado" if s.pausado else "esperando"
    faltam = [c for c in campos if respostas.da_para_responder(c) and _pergunta(c) not in s.sem_resposta]
    if s.respostas:
        s.respostas.cancel()
    if faltam and not s.pausado:
        s.respostas = asyncio.create_task(_responder_por_mim(s, faltam, assinatura))
    if not s.pausado and not (s.lote and not s.lote.done()):
        cadastro.comecar(s)
    if campos:
        # Guarda as últimas telas de cada site (até 10): a janela fecha antes de eu ver o que faltou.
        vaga_na_fila = zlib.crc32("".join(c.rotulo for c in campos).encode()) % 10
        await guardar_estrutura(f"{plataforma(pagina_de(s).url)}-tela{vaga_na_fila}.html")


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
        await escrever(s, c)
    if c.situacao == "falhou":
        raise NavegadorErro("O campo não aceitou. Preencha direto na janela.")
    # Resposta aberta e salário mudam de vaga para vaga: não viram padrão.
    if guardar and c.tipo != "file" and c.chave not in ("aberta", "salario") and not formulario.de_um_item(c):
        await na_sessao(formulario.guardar_resposta, c.rotulo, valor)


async def rascunho(campo_id: str) -> tuple[str, list[str]]:
    s = _sessao()
    c = next((c for c in s.campos if c.id == campo_id), None)
    if c is None:
        raise NavegadorErro("A página mudou. Veja os campos de novo.")
    return await respostas.rascunho(c.rotulo, fatos=s.fatos, vaga=s.vaga)


async def guardar_estrutura(nome: str = "") -> None:
    """A página como o leitor a vê, sem o que foi digitado, para consertar o leitor."""
    s = _sessao()
    partes = []
    for q in pagina_de(s).frames:
        if plataforma(q.url) in s.liberados:
            partes.append(f"<!-- {plataforma(q.url)} -->\n{await q.evaluate(ESTRUTURA)}")
    partes += [f"<!-- lido: {c.tipo} | {c.rotulo} | {c.chave} | {c.situacao} -->" for c in s.campos]
    pasta = DATA_DIR / "formularios"
    pasta.mkdir(parents=True, exist_ok=True)
    nome = nome or f"{plataforma(pagina_de(s).url)}-{datetime.now():%Y%m%d-%H%M%S}.html"
    await asyncio.to_thread((pasta / nome).write_text, "\n".join(partes), encoding="utf-8")


def cadastrar_todos(prefixo: str) -> None:
    s = _sessao()
    if not s.adicionar.get(prefixo):
        raise NavegadorErro("Não achei o botão de adicionar nesta página.")
    if s.lote and not s.lote.done():
        raise NavegadorErro("Já estou cadastrando.")
    s.lote = asyncio.create_task(cadastro.cadastrar_todos(s, prefixo))


def pausar(pausado: bool) -> None:
    s = _sessao()
    s.pausado = pausado
    s.fase = "parado" if pausado else "esperando"
    if not pausado:
        s.assinatura = ()
        s.falharam.clear()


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
    url = s.abas[-1].url if s.abas else ""
    return {
        "aberto": True, "fase": s.fase, "aviso": s.aviso, "url": url,
        "pedir_site": s.pedir_site, "pausado": s.pausado, "escrevendo": s.escrevendo,
        "adicionar": {} if s.lote and not s.lote.done() else s.adicionar,
        "vaga_id": s.vaga_id, "plataforma_id": s.plataforma_id,
        "campos": [asdict(c) for c in s.campos if c.situacao != "ignorado"],
    }
