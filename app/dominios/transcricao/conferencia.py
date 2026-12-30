"""O que o modelo devolve, conferido por código: âncora no corpo da aula e LaTeX em símbolo."""
from __future__ import annotations

import re
import unicodedata

from app.core.logger import get_logger

logger = get_logger()


# ── Q3: o destaque tem que estar ancorado no corpo ────────────────

# Número e potência: o que uma aula ou disse, ou não disse, sem meio-termo.
# Comparados como TOKEN e não como substring — "2" casava dentro de "2019" e
# deixava passar o `2^n` inventado, que é justamente o caso que isto existe para
# pegar.
_NUMERO = re.compile(r"\d+(?:[.,]\d+)?%?|\^\s*\w+")

# Símbolo lógico ficou **fora** de propósito. O modelo escreve `¬P ∨ ¬Q` onde a
# aula fala "não P ou não Q": comparar símbolo contra palavra marcaria como
# suspeito todo destaque bem escrito, e o ⚠ viraria ruído em duas notas.

# Palavra de conteúdo: 6 letras ou mais. Abaixo disso é artigo, preposição e
# verbo de ligação, que aparecem em qualquer texto e não discriminam nada.
_PALAVRA = re.compile(r"[a-zà-ÿ]{6,}", re.IGNORECASE)

# Quanto do vocabulário próprio do destaque precisa existir na aula. Meio, e não
# tudo, porque o modelo reformula: ele diz "conjunção" onde a aula disse "o e".
# Um sinônimo ou dois é reformulação; a metade ausente é outro assunto.
_FRACAO_MINIMA = 0.5

# Prefixo em vez de palavra inteira, para "proposição" casar com "proposições"
# sem arrastar um stemmer para dentro do projeto.
_PREFIXO = 6


def _radicais(texto: str) -> set[str]:
    """Prefixos das palavras de conteúdo, sem acento e em minúsculo."""
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFD", texto.lower())
        if unicodedata.category(c) != "Mn"
    )
    return {p[:_PREFIXO] for p in _PALAVRA.findall(sem_acento)}


def ancorar(destaques: list[str], corpo: str) -> tuple[list[str], list[str]]:
    """Separa os destaques em `(ancorados, suspeitos)`.

    **Pega a invenção de fato**: o que o modelo já sabia sobre o assunto e a aula
    não disse. Dois sinais a denunciam:

    1. **número ausente** — `2^n` não aparece em lugar nenhum da aula;
    2. **vocabulário ausente** — "sentença", "aberta" e "incógnita" também não.

    **Não pega a fórmula invertida.** "A negação de P ou Q é P e Q" tem todas as
    palavras presentes no corpo; o errado é a relação entre elas, e isso é
    semântica, não presença. Contra isso, só a minha leitura.

    Marca, não apaga. O modelo pode estar certo e o corpo
    incompleto (o Whisper perde número o tempo todo); quem decide sou eu.
    """
    numeros_corpo = {n.replace(" ", "") for n in _NUMERO.findall(corpo)}
    radicais_corpo = _radicais(corpo)
    ancorados: list[str] = []
    suspeitos: list[str] = []

    for d in destaques:
        numeros = {n.replace(" ", "") for n in _NUMERO.findall(d)}
        if numeros and not (numeros & numeros_corpo):
            suspeitos.append(d)
            continue

        radicais = _radicais(d)
        # Sem palavra de conteúdo não há o que conferir, e acusar seria pior que
        # não testar: um destaque curto em prosa comum não é acusável.
        if radicais:
            presentes = len(radicais & radicais_corpo) / len(radicais)
            if presentes < _FRACAO_MINIMA:
                suspeitos.append(d)
                continue
        ancorados.append(d)

    if suspeitos:
        logger.warning(
            f"{len(suspeitos)} destaque(s) sem âncora no corpo da aula: "
            + " | ".join(s[:70] for s in suspeitos)
        )
    return ancorados, suspeitos


# O modelo escreve lógica em LaTeX mesmo quando o prompt pede o símbolo. Com a
# barra invertida já preservada pelo `json_extract`, a conversão aqui é uma
# tabela — e uma nota de estudo tem que mostrar `p → q`, não `$p \rightarrow q$`.
_SIMBOLOS = {
    r"\leftrightarrow": "↔", r"\Leftrightarrow": "↔", r"\rightarrow": "→",
    r"\Rightarrow": "→", r"\leftarrow": "←", r"\longrightarrow": "→",
    r"\to": "→", r"\neg": "¬", r"\lnot": "¬", r"\land": "∧", r"\wedge": "∧",
    r"\lor": "∨", r"\vee": "∨", r"\oplus": "⊕", r"\forall": "∀",
    # As formas grandes: numa nota de lógica proposicional o que se quer ler é
    # `∨`, não `⋁`. A substituição é por tamanho decrescente, então estas ganham
    # de `\vee` e `\wedge`.
    r"\bigvee": "∨", r"\bigwedge": "∧", r"\bigcup": "∪", r"\bigcap": "∩",
    r"\exists": "∃", r"\nexists": "∄", r"\in": "∈", r"\notin": "∉",
    r"\cup": "∪", r"\cap": "∩", r"\subset": "⊂", r"\supset": "⊃",
    r"\emptyset": "∅", r"\equiv": "≡", r"\therefore": "∴", r"\neq": "≠",
    r"\leq": "≤", r"\geq": "≥", r"\approx": "≈", r"\times": "×",
    r"\div": "÷", r"\pm": "±", r"\cdot": "·", r"\ldots": "…", r"\dots": "…",
    r"\infty": "∞",
}
_CIFRAO = re.compile(r"\$+([^$]*)\$+")

# Escape de JSON que era LaTeX: `"\bigvee"` vira <backspace> + "igvee", porque
# `\b` é escape válido. `json_extract` cobre os comandos que ele conhece; isto é
# a rede para os outros: nenhum caractere de controle tem o que fazer numa nota.
_CONTROLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def latex_para_simbolo(texto: str) -> str:
    r"""`$p \rightarrow q$` → `p → q`. Tabela, não modelo.

    O prompt pede o símbolo, e às vezes o modelo escreve LaTeX assim mesmo.
    """
    texto = _CONTROLE.sub("", str(texto or ""))
    for comando, simbolo in sorted(_SIMBOLOS.items(), key=lambda kv: -len(kv[0])):
        texto = texto.replace(comando, simbolo)
    # `$...$` sem comando nenhum dentro é enfeite de modelo: `$P$` é só P.
    return _CIFRAO.sub(r"\1", texto)
