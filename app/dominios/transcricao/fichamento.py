"""Título, resumo, destaques, tags e pasta: a catalogação da nota, numa chamada ao LLM."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.core.llm import gateway
from app.core.llm.tipos import LLMErro
from app.core.logger import get_logger
from app.dominios.transcricao.conferencia import ancorar, latex_para_simbolo
from app.dominios.transcricao.limpeza import sem_acento
from app.dominios.transcricao.taxonomia import Vizinho

logger = get_logger()


@dataclass(slots=True)
class Fichamento:
    """O que o modelo decide sobre a nota — tudo corrigível na tela final."""

    titulo: str
    resumo: str = ""
    conceitos: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    pasta: str = ""
    perguntas: list[str] = field(default_factory=list)
    # O que decide se a nota vale a releitura. Sem isto eu reassisto o vídeo.
    destaques: list[str] = field(default_factory=list)
    # Os que citam número, fórmula ou símbolo que **não existe** no corpo da
    # aula. Ficam na nota marcados, não apagados: o modelo pode estar certo e o
    # corpo incompleto — mas eu preciso saber qual conferir. Ver `ancorar`.
    suspeitos: list[str] = field(default_factory=list)
    # Wikilinks para notas do mesmo assunto. 146 das 232 notas do vault se ligam
    # entre si; a que nasce órfã fica fora da teia e some.
    relacionadas: list[str] = field(default_factory=list)


SCHEMA_FICHAMENTO = {
    "type": "object",
    "required": ["titulo", "resumo", "tags"],
    "properties": {
        "titulo": {"type": "string"},
        "resumo": {"type": "string"},
        "destaques": {"type": "array"},
        "conceitos": {"type": "array"},
        "tags": {"type": "array"},
        "pasta": {"type": "string"},
        "perguntas": {"type": "array"},
    },
}

PROMPT_FICHAMENTO = """\
Você vai catalogar uma nota de estudo para um vault do Obsidian que já existe.
{vizinhanca}
PASTAS QUE JÁ EXISTEM:
{pastas}

TAGS QUE JÁ EXISTEM NO VAULT (reaproveite; não crie sinônimo de uma que já está aqui):
{tags}

TÍTULO QUE EU DEI: {tema}

INÍCIO DA NOTA:
{amostra}

Use os SÍMBOLOS direto (¬ ∧ ∨ → ↔ ∀ ∃), nunca LaTeX com barra invertida. Numa
string JSON a barra invertida é escape: "\\neg" vira quebra de linha e "\\land"
invalida o JSON inteiro.

Responda só com este JSON:

{{
  "titulo": "<título curto e específico que cobre a AULA INTEIRA, do primeiro
              ao último assunto do roteiro — não só o primeiro tópico. Se ela
              ensina quatro conectivos, o título é sobre conectivos, não sobre
              o primeiro deles. Sem 'Aula 1' nem 'Vídeo sobre'>",
  "resumo": "<3 frases dizendo o que a aula ensina, cobrindo o roteiro todo.
              Descreva o conteúdo — nunca comente o que a aula deixou de
              fazer nem cite estas instruções>",
  "destaques": ["<3 a 5 AFIRMAÇÕES tiradas da aula: a regra, a fórmula, a
                 definição, o macete. Cada uma tem que ser útil sozinha, sem eu
                 reabrir a nota.
                 SIM: 'O número de linhas de uma tabela verdade é 2^n, com n =
                      número de proposições'
                 SIM: 'Sentença aberta (com incógnita) não é proposição'
                 NÃO: 'Aprenda a usar tabelas verdade'   ← isso é tarefa, não fato
                 NÃO: 'Entenda a importância da lógica'  ← não diz nada
                 Proibido começar com Entenda/Aprenda/Compreenda/Domine/Observe.
                 Só o que a aula afirmou: NÃO explique sigla que ela não
                 explicou, NÃO invente o significado de abreviação.
                 ESPALHE pelo roteiro: se a aula tem quatro assuntos, não tire
                 os cinco destaques do primeiro>"],
  "conceitos": ["<5 a 8 conceitos-chave que a nota explica>"],
  "tags": ["<4 a 7 tags em minúsculo-com-hifen, das que já existem quando servir>"],
  "pasta": "<a pasta mais específica da lista acima que trata deste assunto,
             copiada igual; vazio se nenhuma tratar dele>",
  "perguntas": ["<3 perguntas que esta nota responde, do jeito que eu perguntaria>"]
}}

JSON:"""

_BLOCO_VIZINHOS = """
O QUE EU JÁ TENHO NO VAULT SOBRE ESTE ASSUNTO (a busca semântica achou):
{lista}

Use isto para TRÊS coisas, e só para estas três:
1. escolher a pasta — a de uma dessas notas é quase sempre a certa;
2. reaproveitar o vocabulário e o padrão de título da série (se as irmãs se
   chamam "Assunto 1 — Tema", esta é a próxima da sequência, não um nome novo);
3. conferir uma fórmula ou definição que a transcrição deixou ambígua.

PROIBIDO tirar destaque daqui. Os destaques saem SÓ da aula transcrita abaixo.
Se um fato aparece nas notas do vault e não aparece na aula, ele não entra.
"""


# Quanto da nota o fichamento enxerga. Com os 3.000 caracteres da primeira
# versão ele via 10% de uma aula de 28 min — e os 10% de abertura. Nunca
# chegava na fórmula 2^n, então destacava o que tinha lido: "entenda a
# importância da lógica".
AMOSTRA_INICIO = 2500
AMOSTRA_FATIA = 900
AMOSTRA_FATIAS = 4


def _amostra_para_fichar(corpo: str) -> str:
    """O roteiro da aula primeiro, depois o começo e fatias do resto.

    **A ordem importa.** O modelo ancora no que lê primeiro: com o início da aula
    na frente, 26 minutos sobre quatro conectivos viram a nota "Negação em Lógica
    Proposicional". Os subtítulos são o índice do que a aula cobriu, e mostram o
    escopo inteiro antes de qualquer detalhe.
    """
    if len(corpo) <= AMOSTRA_INICIO + AMOSTRA_FATIA:
        return corpo

    titulos = [linha for linha in corpo.splitlines() if linha.lstrip().startswith("#")]
    resto = corpo[AMOSTRA_INICIO:]
    passo = max(1, len(resto) // AMOSTRA_FATIAS)
    fatias = [resto[i : i + AMOSTRA_FATIA] for i in range(0, len(resto), passo)]

    partes = []
    if titulos:
        partes.append(
            "ROTEIRO DA AULA (todos os assuntos cobertos, do começo ao fim):\n"
            + "\n".join(titulos)
            + "\n\n"
        )
    partes.append("COMEÇO DA AULA:\n" + corpo[:AMOSTRA_INICIO])
    partes.append("\n\nTRECHOS DO RESTO DA AULA:\n\n" + "\n\n[...]\n\n".join(fatias))
    return "".join(partes)


async def fichar(
    corpo: str,
    *,
    tema: str,
    pastas: list[str],
    tags_do_vault: list[str],
    proximos: list[Vizinho] | None = None,
) -> Fichamento:
    """Título, resumo, conceitos, tags e pasta — a catalogação da nota."""
    proximos = proximos or []
    vizinhanca = (
        _BLOCO_VIZINHOS.format(
            lista="\n".join(
                f'- "{v.titulo}" — está em: {v.pasta or "(raiz)"}'
                + (f"\n  trecho: {v.trecho}" if v.trecho else "")
                for v in proximos
            )
        )
        if proximos
        else ""
    )
    prompt = PROMPT_FICHAMENTO.format(
        tema=tema,
        vizinhanca=vizinhanca,
        pastas="\n".join(f"- {p}" for p in pastas) or "- (nenhuma ainda)",
        tags=", ".join(tags_do_vault[:60]) or "(nenhuma ainda)",
        amostra=_amostra_para_fichar(corpo),
    )
    try:
        r = await gateway.gerar(
            prompt,
            tarefa="compreender",
            agente="conhecimento.transcricao.fichamento",
            json_schema=SCHEMA_FICHAMENTO,
            # Catalogar é a tarefa mais determinística do módulo: título, tags e
            # pasta não ganham nada com variedade. Em 0.2 a mesma nota rendia 5
            # destaques numa rodada e 1 na seguinte.
            temperatura=0.1,
        )
        # Modelo pequeno às vezes responde `[...]` no lugar de `{...}`; sem a
        # checagem o `.get` estoura e derruba o fichamento inteiro.
        dado = r.json if isinstance(r.json, dict) else {}
    except LLMErro as e:
        logger.warning(f"Fichamento sem LLM ({type(e).__name__}); usando o título dado.")
        dado = {}

    # Q3: o que cita número ou fórmula ausente do corpo vai marcado. Roda depois
    # dos filtros de forma — não adianta conferir a âncora de um destaque que já
    # foi descartado por ser vago.
    ancorados, suspeitos = ancorar(_destaques_limpos(dado.get("destaques")), corpo)

    return Fichamento(
        titulo=latex_para_simbolo(dado.get("titulo") or tema).strip()[:120],
        resumo=latex_para_simbolo(dado.get("resumo") or "").strip(),
        destaques=ancorados,
        suspeitos=suspeitos,
        conceitos=[latex_para_simbolo(c).strip() for c in (dado.get("conceitos") or [])][:8],
        tags=tags_limpas(dado.get("tags"), tema),
        pasta=_pasta_escolhida(dado.get("pasta"), pastas, proximos),
        perguntas=[str(p).strip() for p in (dado.get("perguntas") or [])][:5],
        relacionadas=[v.wikilink for v in proximos[:4]],
    )


def _pasta_escolhida(bruto, pastas: list[str], proximos: list[Vizinho]) -> str:
    """Onde a nota mora: a pasta que o modelo escolheu, **se ela existir**.

    Exigir também um vizinho fazia sentido com o índice semântico. Sem ele a
    lista de vizinhos é sempre vazia, e toda nota caía em `_inbox`, inclusive a
    que o modelo tinha posto na pasta certa.

    Assunto sem pasta: o prompt pede o campo vazio, e a nota vai para `_inbox`.
    A sugestão aparece na tela, e quem confirma sou eu.
    """
    pedida = str(bruto or "").strip("/ ").strip()
    if pedida in pastas:
        return pedida

    # O modelo inventou pasta: fica a onde mais vizinhos moram — a evidência.
    contagem: dict[str, int] = {}
    for v in proximos:
        if v.pasta:
            contagem[v.pasta] = contagem.get(v.pasta, 0) + 1
    if contagem:
        if pedida:
            logger.info(f"Pasta {pedida!r} não existe; usando a dos vizinhos.")
        return max(contagem, key=lambda p: contagem[p])
    return "_inbox"


MAX_TAG = 32


def _encurtar_tag(tag: str) -> str:
    """Corta no hífen, nunca no meio da palavra.

    `processamento-de-linguagem-natur` é uma tag que não casa com nada e não
    quer dizer nada — pior que a tag longa que ela substituiu. Cortando no
    separador, sobra `processamento-de-linguagem`, que ainda é buscável.
    """
    if len(tag) <= MAX_TAG:
        return tag
    cortada = tag[:MAX_TAG].rsplit("-", 1)[0]
    return cortada or tag[:MAX_TAG]


# "Entenda X", "Aprenda Y" é tarefa de estudo, não coisa lembrada. Uma nota
# cheia dessas frases parece útil e não serve para nada: daqui a um mês eu leio
# "Aprenda a usar tabelas verdade" e continuo sem saber usar tabela verdade.
_DESTAQUE_VAZIO = re.compile(
    r"^\W*(entenda|aprenda|compreenda|domine|observe|estude|revise|fique atento|"
    r"atente|note que|lembre-se de|saiba|memorize|pratique|explore|verifique)\b",
    re.IGNORECASE,
)


# Afirmar que o assunto importa não é afirmar nada sobre o assunto. "A lógica
# proposicional é fundamental para as provas" ocupa uma linha da seção que
# existe para eu não reassistir o vídeo, e não me diz uma regra sequer.
_DESTAQUE_VAGO = re.compile(
    r"\b(é|e) (muito |bastante )?(importante|fundamental|essencial|crucial|"
    r"indispens[áa]vel)\b|^\W*(os |as )?(recursos|materiais|t[óo]picos|conte[úu]dos) "
    r"(de estudo )?(inclu|abordad|apresentad)",
    re.IGNORECASE,
)


def _destaques_limpos(bruto) -> list[str]:
    """Só afirmações. O prompt pede e o código confere — o modelo escorrega."""
    saida: list[str] = []
    for d in bruto or []:
        texto = " ".join(latex_para_simbolo(d).split())
        # Curto demais é rótulo ("Tabela verdade"), não afirmação.
        if len(texto) < 25 or _DESTAQUE_VAZIO.match(texto) or _DESTAQUE_VAGO.search(texto):
            continue
        if texto not in saida:
            saida.append(texto)
    return saida[:5]


def tags_limpas(bruto, tema: str) -> list[str]:
    """`minúsculo-com-hífen`, sem `#`, sem repetido, no máximo 7."""
    saida: list[str] = []
    for t in bruto or []:
        nu = sem_acento(str(t)).strip().lstrip("#")
        nu = _encurtar_tag(re.sub(r"[^a-z0-9]+", "-", nu).strip("-"))
        if nu and nu not in saida:
            saida.append(nu)
    if not saida:
        base = re.sub(r"[^a-z0-9]+", "-", sem_acento(tema)).strip("-")
        saida = [base[:32]] if base else ["transcricao"]
    return saida[:7]
