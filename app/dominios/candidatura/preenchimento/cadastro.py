"""Cadastra experiências, formações e cursos, um por vez, nos sites que pedem assim.

É o único momento em que clico em "Adicionar" e "Salvar". Nada de enviar ou avançar.
"""
from __future__ import annotations

import asyncio
import re

from app.core.logger import get_logger
from app.dominios.candidatura import curriculo
from app.dominios.candidatura.preenchimento import formulario, sessao, sites
from app.dominios.candidatura.preenchimento.leitura import atualizar, ler
from app.dominios.candidatura.preenchimento.regras import Campo, plataforma
from app.dominios.candidatura.preenchimento.sessao import (
    Error,
    NavegadorErro,
    Sessao,
    agindo,
    ceder,
    esquecer_anexo,
    mouse_ate,
    pagina_de,
)

logger = get_logger(__name__)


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
CARREGANDO = re.compile(r"\b(carregando|loading)\b", re.I)
NOME_DO_ITEM = {"curso": "curso_nome", "exp": "exp_empresa", "form": "form_instituicao"}


def conferir_listas(s: Sessao, texto: str, campos: list[Campo]) -> dict[str, list[int]]:
    """Anota o que o site já mostra como cadastrado e onde dá para adicionar."""
    usados = formulario.ja_na_pagina(s.fatos, texto)
    for k, quais in formulario.nos_cartoes(s.fatos, campos).items():
        usados[k] = sorted(quais.union(usados[k]))
    linhas = [x.strip() for x in texto.splitlines()]
    s.texto, s.usados, s.adicionar = texto, usados, {}
    outras = sites.do_site(plataforma(pagina_de(s).url), "NAO_ADICIONAR", ())
    for k, padrao in ABRIR.items():
        if k in outras:
            continue
        botao = k in s.icones or any(padrao.search(x) for x in linhas)
        if usados[k] or botao:  # aqui dá para ver a lista
            s.vistos.setdefault(k, set()).update(usados[k])
            s.listas[k] = texto
            if formulario.talvez_repetido(s.fatos, k, usados, texto):
                s.repetidos.add(k)
        usados[k] = sorted(s.vistos.get(k, ()))
        if botao and (n := formulario.quantos_faltam(s.fatos, k, usados)):
            s.adicionar[k] = n
    return usados


def _preenchido(s: Sessao, prefixo: str, nome: str | None) -> Campo | None:
    """O campo do nome, se o formulário deste item já está preenchido na tela."""
    return next((c for c in s.campos if c.chave == NOME_DO_ITEM[prefixo] and c.valor == nome
                 and c.situacao == "preenchido"), None)


def certificados_da_vaga(s: Sessao) -> list[str]:
    if not s.vaga:
        return []
    da_vaga = curriculo.certificacoes_da_vaga(s.fatos, s.vaga.analise_json, s.vaga.titulo)
    return [c["nome"] for c in da_vaga if c.get("cadastro", True)]


def _certificados_a_tentar(s: Sessao) -> list[str]:
    return [n for n in certificados_da_vaga(s) if (pagina_de(s).url, "certificado", n) not in s.tentados]


async def _certificar(s: Sessao, certificar) -> None:
    """Escolhe um certificado. A volta seguinte preenche número, data e anexo dele, e chama o próximo."""
    try:
        # Um painel novo recria os campos: o que o Claude está respondendo não acharia mais o seu.
        await _ate(s, lambda: not s.respostas or s.respostas.done(), "O Claude demorou demais para responder.", 120)
        async with s.trava:
            nomes = _certificados_a_tentar(s)
            for nome in nomes:
                await ceder(s)
                if s.pausado:
                    return
                async with agindo(s):
                    s.aviso = f"Procurando na lista da empresa: {nome}"
                    feito = await certificar(pagina_de(s).main_frame, nome, formulario.mesma_opcao)
                s.aviso = ""
                if feito is None:
                    return
                s.tentados.add((pagina_de(s).url, "certificado", nome))
                if feito:
                    esquecer_anexo(s, nome)
                    s.assinatura = ()  # lê a página de novo, agora com este painel
                    return
    except (Error, NavegadorErro) as e:
        if s.pausado:
            return
        s.tentados |= {(pagina_de(s).url, "certificado", n) for n in certificados_da_vaga(s)}
        logger.warning(f"Formulário: parei nas certificações ({type(e).__name__})")
        s.aviso = "Parei nas certificações. Se ficou um painel vazio, clique em Excluir nele."


def comecar(s: Sessao) -> None:
    """Com a lista à vista, ou com o próximo item já preenchido num formulário que o dono abriu."""
    certificar = sites.do_site(plataforma(pagina_de(s).url), "certificar")
    if certificar and _certificados_a_tentar(s):
        s.lote = asyncio.create_task(_certificar(s, certificar))
        return
    for k in ("exp", "form", "curso"):
        nome = formulario.proximo(s.fatos, k, s.usados)
        aberto = k in s.vistos and _preenchido(s, k, nome) is not None
        # Uma vez por item em cada página: se der errado, não insisto.
        chave = (pagina_de(s).url, k, nome, aberto)
        if nome and (s.adicionar.get(k) or aberto) and chave not in s.tentados and k not in s.repetidos:
            s.tentados.add(chave)
            s.lote = asyncio.create_task(cadastrar_todos(s, k))
            return


async def cadastrar_todos(s: Sessao, prefixo: str) -> None:
    feitos = 0
    try:
        await _parar_de_carregar(s)
        while nome := formulario.proximo(s.fatos, prefixo, s.usados):
            s.aviso = f"Cadastrando: {nome} (faltam {formulario.quantos_faltam(s.fatos, prefixo, s.usados)})"
            campo = await _formulario_aberto(s, prefixo, nome)
            havia = formulario.vezes_na_lista(s.listas.get(prefixo, ""), nome)
            if not campo.cartao:  # o cartão já está na lista: o site grava sozinho
                await _clicar_salvar(s, campo, prefixo)
            await _ate(s, lambda nome=nome, havia=havia: _foi_salvo(s, prefixo, nome, havia),
                       f"O site não mostrou '{nome}' como salvo. Veja se falta um campo obrigatório nele.")
            feitos += 1
        s.aviso = f"Pronto: cadastrei {feitos}. Confira a lista antes de avançar."
        s.assinatura = ()  # lê a página de novo e passa para a próxima parte
    except NavegadorErro as e:
        s.aviso = f"Parei depois de {feitos}. {e}"
    except Error as e:
        logger.warning(f"Formulário: parei de cadastrar ({type(e).__name__})")
        s.aviso = f"Parei depois de {feitos}: o site não respondeu ao clique."


async def _parar_de_carregar(s: Sessao) -> None:
    """A lista que ainda não chegou parece vazia, e eu cadastraria tudo de novo."""
    for _ in range(10):
        antes = s.texto
        await asyncio.sleep(2 * sessao.INTERVALO)
        if s.texto == antes and not CARREGANDO.search(antes):
            return


def _foi_salvo(s: Sessao, prefixo: str, nome: str, havia: int) -> bool:
    if formulario.proximo(s.fatos, prefixo, s.usados) != nome:
        return True
    # O site pode mudar o cargo ou o curso, mas o nome apareceu mais uma vez na lista.
    if formulario.vezes_na_lista(s.listas.get(prefixo, ""), nome) <= havia:
        return False
    este = next(i for i in range(len(s.usados[prefixo]) + 1) if i not in s.usados[prefixo])
    s.vistos.setdefault(prefixo, set()).add(este)
    s.usados[prefixo] = sorted(s.vistos[prefixo])
    return True


async def _ate(s: Sessao, pronto, erro: str, segundos: int = 20) -> None:
    """Espera o acompanhamento ler a página de novo e a condição valer."""
    faltam = int(segundos / sessao.INTERVALO)
    while faltam > 0:
        if s.pausado:
            raise NavegadorErro("Você pausou.")
        if s.fase not in ("sua_vez", "lendo", "preenchendo"):  # nem o tempo do dono nem o meu contam
            faltam -= 1
        if pronto():
            return
        await asyncio.sleep(sessao.INTERVALO)
    raise NavegadorErro(erro)


async def _formulario_aberto(s: Sessao, prefixo: str, nome: str) -> Campo:
    """Abre o formulário do próximo item, se preciso, e espera ele ser preenchido."""
    if not _preenchido(s, prefixo, nome):
        async with s.trava:
            await ceder(s)
            for quadro in pagina_de(s).frames:
                if plataforma(quadro.url) not in s.liberados:
                    continue
                botao = quadro.get_by_text(ABRIR[prefixo]).locator("visible=true").last
                if not await botao.count():
                    botao = quadro.locator(f'[data-copiloto-adicionar="{prefixo}"]')
                if await botao.count():
                    async with agindo(s):
                        await mouse_ate(pagina_de(s), botao)
                        await botao.click(timeout=5000)
                    break
    await _ate(s, lambda: _preenchido(s, prefixo, nome) and s.fase == "esperando", f"O formulário de '{nome}' não abriu ou não aceitou o nome.")
    # O nível ou outra escolha pode estar com o Claude: salvar antes deixaria vazio.
    await _ate(s, lambda: not s.respostas or s.respostas.done(), "O Claude demorou demais para responder.", 120)
    campo = _preenchido(s, prefixo, nome)
    if not campo:
        raise NavegadorErro(f"O formulário de '{nome}' fechou antes de eu salvar.")
    faltou = [c.rotulo for c in s.campos if c.obrigatorio and not c.atual and c.secao == campo.secao]
    if faltou:
        raise NavegadorErro(f"Em '{nome}', preencha: {', '.join(faltou)}. Salve e me peça de novo.")
    return campo


async def _clicar_salvar(s: Sessao, campo: Campo, prefixo: str) -> None:
    """O "Salvar" do mesmo formulário: o mais próximo do campo do nome."""
    async with s.trava:
        if await ceder(s):
            atualizar(s, *(await ler(s))[:2])
        alvo = s.quadros[campo.id].locator(f'[data-copiloto="{campo.id.split("-", 1)[1]}"]')
        for nivel in range(1, 12):
            em_volta = alvo.locator(f"xpath=ancestor::*[{nivel}]")
            botao = em_volta.get_by_role("button", name=SALVAR).locator("visible=true")
            if await botao.count():
                async with agindo(s):
                    await mouse_ate(pagina_de(s), botao.last)
                    await botao.last.click(timeout=5000)
                return
            if await em_volta.get_by_role("button", name=ABRIR[prefixo]).locator("visible=true").count():
                break  # já saí do formulário: o próximo "Adicionar" seria de outra parte da página
    raise NavegadorErro("Não achei o botão de salvar deste formulário. Salve você e me peça de novo.")
