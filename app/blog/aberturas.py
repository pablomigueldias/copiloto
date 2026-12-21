"""As 21 fórmulas de abertura do LinkedIn, e o que o código confere nelas.

Traduzidas e adaptadas de `hooks.json`, do linkedin-agent-skill de Jake
Schincariol (MIT): https://github.com/Jakeschincariol/linkedin-agent-skill

O modelo propõe três aberturas de fórmulas diferentes e escolhe uma. O que não
fica na mão dele é a honestidade: fórmula que vive de número só é oferecida se o
post tem número, e abertura com número que não está no post é descartada.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

QUANTAS = 3


@dataclass(frozen=True, slots=True)
class Formula:
    id: int
    nome: str
    modelo: str
    cuidado: str
    exige_numero: bool = False


FORMULAS: tuple[Formula, ...] = (
    Formula(1, "Contra o senso comum", "Todo mundo diz {conselho comum}. Depois de {experiência}, acho que está errado.", "a crença precisa ser mesmo comum"),
    Formula(2, "Número na mesa", "Fiz {coisa} por {N dias}. Aconteceu isto: {resultado}.", "o número vem na primeira linha", True),
    Formula(3, "Confissão de erro", "{Custo} foi o que {um erro} me custou.", "erro de verdade, não elogio disfarçado", True),
    Formula(4, "Antes e depois", "Antes, {estado ruim}. Hoje, {estado bom}. A diferença foi {uma coisa}.", "uma causa só"),
    Formula(5, "Promessa de lista", "{N} coisas que eu queria saber antes de {marco}.", "no máximo 10, e o post precisa ter a lista", True),
    Formula(6, "O que ninguém conta", "Depois de {N tempo} fazendo {coisa}, esta é a parte que ninguém põe no {curso/tutorial}.", "só com tempo real, e sem entregar o óbvio", True),
    Formula(7, "Chamada direta", "Se você ainda {hábito ultrapassado}, pare.", "sem desprezo por quem lê"),
    Formula(8, "Dilema", "{Situação concreta com custo}. O que você faz?", "precisa haver dúvida real entre dois caminhos"),
    Formula(9, "Cena com fala", "\"{Fala}\" — e, em seguida, quem disse e por que importou.", "só fala que está no post, literal; sem travessão no texto final"),
    Formula(10, "A prova", "{Resultado medido}. {Uma frase de contexto}.", "número sem história não segura ninguém", True),
    Formula(11, "Quebra de mito", "{Explicação popular} não é o motivo de {problema}.", "diga logo depois qual é o motivo"),
    Formula(12, "Comparação", "{Opção cara} contra {opção barata}. {Veredito}.", "reconheça no que a cara é melhor", True),
    Formula(13, "Permissão", "Você pode {coisa que dá culpa}.", "específico do trabalho de quem lê, nunca autoajuda"),
    Formula(14, "Frase seca", "{Uma linha de até quatro palavras.}", "a linha seguinte tem que explicar"),
    Formula(15, "Alerta", "{Prática comum} está te custando {algo} sem você notar.", "traga a saída no mesmo post"),
    Formula(16, "Bom contra ótimo", "Um bom {papel} {faz X}. Um ótimo {papel} {faz Y}.", "Y é outra ação, não mais esforço"),
    Formula(17, "Âncora de tempo", "{Tarefa} levava {tempo longo}. Agora leva {tempo curto}.", "os dois tempos precisam estar no post", True),
    Formula(18, "Regra impopular", "Eu não {prática aceita}. O motivo: {razão}.", "só regra que eu sigo de verdade"),
    Formula(19, "Lacuna", "O melhor {coisa} que eu {verbo} {quebrou a regra óbvia}.", "feche a lacuna até o segundo parágrafo"),
    Formula(20, "Desisti disto", "Eu {larguei/apaguei/cancelei} {coisa de valor}. {Resultado}.", "conte também o que custou"),
    Formula(21, "Valor direto", "Este é o {artefato} que usei para {resultado}. Pode copiar.", "o artefato precisa estar no post"),
)
_POR_ID = {f.id: f for f in FORMULAS}

_CODIGO = re.compile(r"```.*?```", re.DOTALL)
_URL = re.compile(r"https?://\S+")
_NUMERO = re.compile(r"\d+(?:[.,]\d+)*")
# "três trechos" no post autoriza "3 trechos" na abertura.
_EXTENSO = {
    "dois": "2", "duas": "2", "três": "3", "quatro": "4", "cinco": "5", "seis": "6",
    "sete": "7", "oito": "8", "nove": "9", "dez": "10",
}


def _numeros(texto: str) -> set[str]:
    return set(_NUMERO.findall(_URL.sub(" ", texto)))


def numeros_inventados(texto: str, fonte: str) -> list[str]:
    """Os números do texto que o post não tem. Link não conta."""
    conhecidos = _numeros(fonte)
    conhecidos |= {_EXTENSO[p] for p in re.findall(r"\w+", fonte.lower()) if p in _EXTENSO}
    return sorted(_numeros(texto) - conhecidos)


def permitidas(fonte: str) -> list[Formula]:
    """As fórmulas que cabem neste post. Número dentro de código não é resultado."""
    tem_numero = bool(_numeros(_CODIGO.sub(" ", fonte)))
    return [f for f in FORMULAS if tem_numero or not f.exige_numero]


def para_prompt(formulas: list[Formula]) -> str:
    return "\n".join(f"{f.id} | {f.nome}: {f.modelo} Cuidado: {f.cuidado}." for f in formulas)


@dataclass(slots=True)
class Saida:
    propostas: list[tuple[int, str]]
    escolhida: int | None
    motivo: str
    texto: str


_PROPOSTA = re.compile(r"^(\d{1,2})\s*\|\s*(.+)$")
_ESCOLHIDA = re.compile(r"^ESCOLHIDA:\s*(\d{1,2})\s*(?:\|\s*(.*))?$", re.IGNORECASE)


def sem_aspas_em_volta(texto: str) -> str:
    """Tira as aspas que embrulham o texto inteiro, e só elas.

    Um `strip('"')` comeria a primeira aspa de uma abertura que começa com fala.
    """
    if len(texto) > 1 and texto[0] == texto[-1] == '"' and '"' not in texto[1:-1]:
        return texto[1:-1].strip()
    return texto


def ler_saida(bruto: str) -> Saida:
    """Cabeçalho (propostas e escolha) e depois o texto.

    Lê linha a linha enquanto parecer cabeçalho. Se o modelo devolver só o texto,
    ele passa inteiro: perder as alternativas não é motivo para perder o post.
    """
    limpo = bruto.strip()
    if limpo.startswith("```"):
        limpo = re.sub(r"^```\w*\n|\n```$", "", limpo).strip()
    saida = Saida([], None, "", "")
    linhas = limpo.splitlines()
    i = 0
    for i, linha in enumerate(linhas):  # noqa: B007 - `i` é onde o texto começa
        atual = linha.strip()
        if m := _PROPOSTA.match(atual):
            saida.propostas.append((int(m.group(1)), sem_aspas_em_volta(m.group(2).strip())))
        elif m := _ESCOLHIDA.match(atual):
            saida.escolhida = int(m.group(1))
            saida.motivo = (m.group(2) or "").strip()
        elif atual and atual.upper().rstrip(":") != "ABERTURAS" and not re.fullmatch(r"-{3,}", atual):
            break
    else:
        i = len(linhas)
    saida.texto = sem_aspas_em_volta("\n".join(linhas[i:]).strip())
    return saida


def montar(saida: Saida, texto: str, fonte: str, *, recusar) -> list[dict]:
    """As aberturas que vão para a tela.

    A escolhida é o primeiro parágrafo do texto **final**, que pode ter mudado na
    correção. As outras só entram se passarem: fórmula oferecida, sem repetir, sem
    número inventado e sem o que `recusar(texto)` acusar.
    """
    ids = {f.id for f in permitidas(fonte)}
    vistas: set[int] = set()
    prontas: list[dict] = []
    for numero, proposta in saida.propostas:
        if numero not in ids or numero in vistas:
            continue
        escolhida = numero == saida.escolhida
        if escolhida:
            proposta = re.split(r"\n\s*\n", texto, maxsplit=1)[0].strip()
        elif numeros_inventados(proposta, fonte) or recusar(proposta):
            continue
        vistas.add(numero)
        prontas.append(
            {"formula": numero, "nome": _POR_ID[numero].nome, "texto": proposta, "escolhida": escolhida}
        )
    return prontas
