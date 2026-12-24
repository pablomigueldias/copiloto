"""A camada que vale: nenhuma tecnologia fora do perfil passa."""
from __future__ import annotations

import re

from app.dominios.candidatura import ats
from app.dominios.candidatura.perfil import Fatos, normalizar, tecnologias_citadas

# As palavras que aparecem dentro das expansões de sigla que o PRÓPRIO código
# escreve (`ats.SIGLAS`: RAG → "Retrieval-Augmented Generation").
#
# Sem isto, a anti-alucinação rejeita o resumo por citar "Generation", que o
# `_expandir_siglas` insere sozinho, e o currículo cai em silêncio para o
# `resumo` estático do perfil.
_PALAVRAS_DE_EXPANSAO: frozenset[str] = frozenset(
    palavra
    for expansao in ats.SIGLAS.values()
    for palavra in normalizar(expansao).split()
    if len(palavra) > 1
)


def verificar(texto: str, fatos: Fatos, *, extras: frozenset[str] = frozenset()) -> str | None:
    """Devolve a primeira tecnologia inventada, ou None se o texto é honesto.

    `extras` libera termos que são verdade mas não vêm do perfil — o nome da
    empresa da vaga, por exemplo, que pode aparecer legitimamente no resumo.
    """
    # Item de várias palavras vale inteiro: "Prompt Engineering" é meu, "Engineering" sozinho não.
    for item in fatos.rotulos.values():
        if " " in item:
            texto = re.sub(rf"(?<!\w){re.escape(item)}(?!\w)", "item", texto, flags=re.I)
    # "Analista" é o meu cargo, não tecnologia: citá-lo derrubava o resumo todo.
    cargos = {p for e in fatos.experiencias for p in normalizar(e.get("cargo", "")).split()}
    for termo in sorted(tecnologias_citadas(texto)):
        if termo in extras or termo in cargos or fatos.conheco(termo):
            continue
        # Escrever a sigla por extenso não é inventar: é a mesma coisa que o
        # `expansor()` faz, e por regra do próprio ATS.
        if all(p in _PALAVRAS_DE_EXPANSAO for p in normalizar(termo).split()):
            continue
        return termo
    return None
