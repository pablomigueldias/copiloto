"""Quais certificações entram nesta vaga."""
from __future__ import annotations

import re

from app.dominios.candidatura import ats
from app.dominios.candidatura.extrator import Requisitos
from app.dominios.candidatura.perfil import Fatos, normalizar

# Palavras que toda vaga usa e que não dizem nada sobre o assunto dela.
#
# Elas vêm dos requisitos escritos em prosa ("Garantir observabilidade, testes e
# qualidade de código") e, contadas como se fossem termo técnico, elegem
# certificação por acaso: "Do Figma ao código" entrou por **código**, e
# "Coaching para Alta Performance em TI" por **alta** e **performance** — numa
# vaga de engenharia de dados.
#
# O efeito era pior que uma lista ruim: quase toda certificação empatava em 1
# ponto, e o desempate era a ordem em que elas saíam do banco. Reimportar o
# perfil trocava as certificações do currículo sem ninguém mexer em nada.
#
# Duas famílias, e as duas apareceram numa vaga real:
#
# - **funcional**: "Infraestrutura como código" traz `como`, que elegeu
#   "DIO Agent: Nunca Mais Estude". O filtro de `len > 3` não pega essas —
#   `como`, `mais`, `para` e `entre` têm quatro ou mais letras.
# - **de processo**: "Garantir observabilidade, testes e qualidade de código"
#   traz `garantir`, `qualidade` e `codigo`.
_PALAVRAS_DE_PROCESSO = frozenset({
    # funcionais do português (o `len > 3` não alcança)
    "ainda", "alem", "algumas", "alguns", "apenas", "aquele", "assim",
    "atraves", "cada", "como", "conforme", "deve", "devera", "entre", "essa",
    "esse", "esta", "este", "isso", "junto", "mais", "menos", "mesmo", "muito",
    "onde", "outra", "outro", "para", "pela", "pelo", "pouco", "porque",
    "qualquer", "quando", "seja", "sendo", "seus", "sobre", "suas", "tambem",
    "todas", "todos",
    # genéricas de anúncio de vaga
    "anos", "area", "areas", "forma", "meses", "nivel", "requisito",
    "requisitos", "responsabilidades", "vaga",
    "alta", "ambiente", "apoiar", "atuar", "capacidade", "cliente", "codigo",
    "conhecimento", "construir", "criar", "desenvolver", "dominio", "equipe",
    "executar", "experiencia", "ferramentas", "garantir", "habilidade",
    "implementar", "integrar", "manter", "negocio", "orquestrar", "participar",
    "performance", "processos", "projeto", "projetos", "qualidade", "realizar",
    "sistema", "sistemas", "solucao", "solucoes", "tecnologias", "time",
    "trabalhar", "vivencia",
    "aplicacao", "aplicacoes", "aplicada", "pratica", "praticas", "basicos",
    "basicas", "conhecimentos", "nocoes", "fundamentos", "introducao",
})


def _horas(c: dict) -> float:
    """"33h30" → 33.5. Sem carga informada, zero."""
    m = re.match(r"(\d+)\s*h\s*(\d+)?", str(c.get("carga") or ""))
    return int(m[1]) + int(m[2] or 0) / 60 if m else 0.0


def certificacoes_da_vaga(fatos: Fatos, analise: dict | None) -> list[dict]:
    """Quais certificados informar nesta vaga, do mais para o menos importante."""
    if not analise:
        return []
    campos = {k: v for k, v in analise.items() if k in ("stack", "obrigatorios", "desejaveis")}
    # A folha do currículo só comporta seis; a tela, não.
    return _selecionar_certificacoes(fatos, Requisitos(**campos), n=8)


def _selecionar_certificacoes(fatos: Fatos, requisitos: Requisitos, *, n: int = 6) -> list[dict]:
    """As certificações que tocam o ASSUNTO da vaga — código puro, sem inferência."""
    pedido = {normalizar(t) for t in requisitos.stack}
    pedido |= {
        p
        for r in requisitos.obrigatorios + requisitos.desejaveis
        for p in normalizar(r).split()
        if len(p) > 3 and p not in _PALAVRAS_DE_PROCESSO
    }
    pedido.discard("")

    # Nome próprio de tecnologia que a vaga cita. Vale mais que palavra de
    # assunto: "Bedrock" só aparece se o curso for daquilo.
    forte = {t for t in (normalizar(x) for x in requisitos.stack) if t}
    # A vaga escreve "IA" e o certificado, "Inteligência Artificial".
    tudo = normalizar(" ; ".join(
        (*requisitos.stack, *requisitos.obrigatorios, *requisitos.desejaveis)
    ))
    if ats.contem_termo("machine learning", tudo):
        forte.add("machine learning")
        pedido.add("machine learning")
        pedido -= {"machine", "learning"}
    if any(ats.contem_termo(t, tudo) for t in ("ia", "inteligencia artificial")):
        forte.add("inteligencia artificial")
        pedido.add("inteligencia artificial")
        pedido -= {"inteligencia", "artificial"}  # o mesmo termo não conta três vezes

    def pontos(c: dict) -> tuple[int, int]:
        """(termos da stack que casaram, termos de assunto que casaram).

        A descrição entra junto: "Fundamentos de SOC" não casa com "segurança"
        pelo nome, mas a descrição dele fala de monitoramento. O nome do curso
        raramente usa a palavra que a vaga usa.

        Por palavra inteira, e não substring: "rds" não pode casar dentro de
        "wordsmith", nem "s3" dentro de "css3".
        """
        texto = normalizar(
            f"{c.get('nome', '')} {c.get('tema', '')} {c.get('descricao', '')}"
        )
        casaram = {termo for termo in pedido if ats.contem_termo(termo, texto)}
        return (len(casaram & forte), len(casaram))

    def entra(c: dict) -> bool:
        """Um termo genérico sozinho não é evidência de relevância.

        Foi assim que "Do Figma ao código" entrou numa vaga de dados: casou em
        **design**, porque a vaga dizia "Design de plataformas SaaS". Um acerto
        de palavra solta é o mesmo sorteio de antes, com outra roupa.

        Passa quem casa um nome próprio de tecnologia da vaga (aí não há
        coincidência) ou pelo menos dois termos de assunto (aí não é acaso).
        """
        stack_casada, total = pontos(c)
        return stack_casada >= 1 or total >= 2

    # Ordenar pelo nome no empate: sem isso a lista sai na ordem do banco, e
    # reimportar o perfil troca as certificações do currículo.
    def forca(c: dict) -> int:
        """Nome próprio pesa o dobro de palavra de assunto, e não infinito.

        Ordenar por "casou stack? então na frente" fazia um acerto isolado —
        "Python 3 - Mundo 1" casando `python` — passar à frente de um curso que
        casava dois termos do assunto da vaga.
        """
        stack_casada, total = pontos(c)
        # Curso de até duas horas é apresentação do assunto, não domínio dele.
        curto = 0 < _horas(c) <= 2
        return 2 * stack_casada + total - (2 if curto else 0)

    # `"mostrar": false` no perfil tira a certificação de qualquer currículo. É
    # decisão minha, caso a caso ("Python 3 - Mundo 1" é introdutório; "Fundamentos
    # de SOC" não é segurança em cloud), e não uma regra que o casador adivinha.
    candidatas = [c for c in fatos.certificacoes if c.get("mostrar", True) is not False]
    # "Boas-vindas ao Bootcamp X" é a aula de abertura do "Bootcamp X".
    nomes = [normalizar(c.get("nome", "")) for c in candidatas if c.get("nome")]
    candidatas = [
        c for c in candidatas
        if not normalizar(c.get("nome", "")).startswith("boas-vindas")
        or not any(
            x != normalizar(c["nome"]) and x in normalizar(c["nome"]) for x in nomes
        )
    ]
    # No empate, o curso mais longo: 18 horas dizem mais que uma.
    ordenadas = sorted(
        candidatas, key=lambda c: (-forca(c), -_horas(c), normalizar(c.get("nome", "")))
    )
    relevantes = [c for c in ordenadas if entra(c)]
    # Sem nenhuma relevante, vale mostrar as que existem — currículo sem seção
    # de certificação nenhuma perde uma seção inteira. Com alguma, **só** as
    # relevantes: seis certificações diluídas pesam menos que três que casam.
    return (relevantes or ordenadas)[:n]
