"""Quais certificações entram nesta vaga."""
from __future__ import annotations

import re

from app.dominios.candidatura import ats
from app.dominios.candidatura.extrator import Requisitos
from app.dominios.candidatura.perfil import Fatos, normalizar

# Palavras que toda vaga usa e que não dizem nada sobre o assunto dela.
#
# Elas vêm dos requisitos escritos em prosa e, contadas como termo técnico, elegem
# certificação por acaso: "Do Figma ao código" entraria por **código** numa vaga
# de engenharia de dados. Pior, quase tudo empata em 1 ponto e quem desempata é a
# ordem do banco.
#
# Duas famílias:
#
# - **funcional**: `como`, `mais`, `para`, `entre` — têm quatro ou mais letras, e
#   o filtro de `len > 3` não as pega;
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


# A vaga e o certificado chamam a mesma coisa de nomes diferentes: vale o assunto.
_ASSUNTOS = {
    "inteligencia artificial": ("ia", "ai", "inteligencia artificial"),
    "machine learning": ("ml", "machine learning", "aprendizado de maquina"),
    "agentes de ia": ("agentes de ia", "agentes inteligentes", "ai agents", "agentes autonomos"),
    "ia generativa": ("ia generativa", "genai", "generative ai", "inteligencia artificial generativa"),
    "engenharia de prompt": ("engenharia de prompt", "engenharia de prompts", "prompt engineering", "prompting", "prompts"),
    "nlp": ("nlp", "pln", "processamento de linguagem natural"),
}


def _assuntos(texto: str) -> set[str]:
    texto = texto.replace("/", " ")  # "IA/ML" são dois
    return {a for a, nomes in _ASSUNTOS.items() if any(ats.contem_termo(n, texto) for n in nomes)}


def _horas(c: dict) -> float:
    """"33h30" → 33.5. Sem carga informada, zero."""
    m = re.match(r"(\d+)\s*h\s*(\d+)?", str(c.get("carga") or ""))
    return int(m[1]) + int(m[2] or 0) / 60 if m else 0.0


def certificacoes_da_vaga(fatos: Fatos, analise: dict | None, titulo: str = "") -> list[dict]:
    """Quais certificados informar nesta vaga, do mais para o menos importante."""
    if not analise:
        return []
    campos = {k: v for k, v in analise.items() if k in ("stack", "obrigatorios", "desejaveis")}
    # A folha do currículo só comporta seis; a tela, não.
    return _selecionar_certificacoes(fatos, Requisitos(**campos), titulo=titulo, n=8)


def _selecionar_certificacoes(
    fatos: Fatos, requisitos: Requisitos, *, titulo: str = "", n: int = 6
) -> list[dict]:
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
    tudo = normalizar(" ; ".join(
        (*requisitos.stack, *requisitos.obrigatorios, *requisitos.desejaveis)
    ))
    # O assunto do cargo pode estar só no título: "Desenvolvedor de IA" que pede Python e SQL.
    do_titulo = _assuntos(normalizar(titulo))
    assuntos = _assuntos(tudo) | do_titulo
    # As palavras soltas de um assunto não contam de novo: "machine" e "learning".
    ditas = {p for a in assuntos for nome in _ASSUNTOS[a] for p in (nome, *nome.split())}
    pedido = (pedido - ditas) | assuntos
    forte = (forte - ditas) | assuntos

    def texto_de(c: dict) -> str:
        return normalizar(f"{c.get('nome', '')} {c.get('tema', '')} {c.get('descricao', '')}")

    def pontos(c: dict) -> tuple[int, int]:
        """(termos da stack que casaram, termos de assunto que casaram).

        A descrição entra junto: "Fundamentos de SOC" não casa com "segurança"
        pelo nome, mas a descrição dele fala de monitoramento. O nome do curso
        raramente usa a palavra que a vaga usa.

        Por palavra inteira, e não substring: "rds" não pode casar dentro de
        "wordsmith", nem "s3" dentro de "css3".
        """
        texto = texto_de(c)
        casaram = {termo for termo in pedido if ats.contem_termo(termo, texto)} | (assuntos & _assuntos(texto))
        return (len(casaram & forte), len(casaram))

    def entra(c: dict) -> bool:
        """Um termo genérico sozinho não é evidência de relevância.

        "Do Figma ao código" casaria em **design** com uma vaga de dados que diz
        "Design de plataformas SaaS".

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
        do_cargo = bool(do_titulo & _assuntos(texto_de(c)))
        return 2 * stack_casada + total + 2 * do_cargo - (2 if curto else 0)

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
