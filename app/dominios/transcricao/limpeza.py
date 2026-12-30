"""O que o código resolve sem o modelo: glossário, muleta, ruído de vídeo e corte em blocos."""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

from app.core.config import REPO_DATA_DIR
from app.core.logger import get_logger

logger = get_logger()


GLOSSARIO_PADRAO = REPO_DATA_DIR / "glossario.json"

# Blocos de ~600 palavras: cabe folgado nos 8k de contexto junto do prompt, e é
# grande o bastante para o modelo ver o assunto inteiro de um tópico.
PALAVRAS_POR_BLOCO = 600
# Abaixo disso não vale partir: um bloco de 80 palavras vira um subtítulo solto.
MINIMO_PARA_PARTIR = 900

_FIM_DE_FRASE = re.compile(r"(?<=[.!?…])\s+")

# Muleta de fala. Sai por código porque é lista fechada e o modelo às vezes
# "corrige" trocando por outra muleta.
_MULETAS = re.compile(
    r"\b(né|tá|tipo assim|então assim|é isso aí|beleza|ok pessoal|"
    r"galera|pessoal)\b[,.]?\s*",
    re.IGNORECASE,
)
_REPETIDA = re.compile(r"\b(\w+)(\s+\1\b){1,}", re.IGNORECASE)
_ESPACOS = re.compile(r"[ \t]{2,}")


# ── 1. Glossário: o que o Whisper erra ────────────────────────────


def carregar_glossario(caminho: Path | None = None) -> dict[str, str]:
    """`{errado: certo}`. Arquivo ausente não é erro — só significa sem correção."""
    alvo = caminho or GLOSSARIO_PADRAO
    if not alvo.exists():
        logger.info(f"Sem glossário em {alvo}; a transcrição vai crua.")
        return {}
    try:
        bruto = json.loads(alvo.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        logger.warning(f"Glossário ilegível ({e}); seguindo sem ele.")
        return {}

    # Aceita os dois formatos: {"certo": ["errado", ...]} é como se escreve à
    # mão (agrupado pelo termo), {"errado": "certo"} é como se aplica.
    plano: dict[str, str] = {}
    for chave, valor in bruto.items():
        if chave.startswith("_"):
            continue          # `_leia_me` e afins são comentário, não regra
        if isinstance(valor, list):
            for errado in valor:
                plano[str(errado).lower()] = chave
        else:
            plano[str(chave).lower()] = str(valor)
    return plano


def sem_acento(t: str) -> str:
    t = unicodedata.normalize("NFKD", t.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def aplicar_glossario(texto: str, glossario: dict[str, str]) -> tuple[str, list[str]]:
    """Troca os termos errados e devolve o que foi trocado.

    Ignora acento e caixa na hora de casar, mas escreve o termo exatamente como
    está no glossário: "Fast Api", "fast api" e "fastapi" viram todos "FastAPI".
    """
    if not glossario:
        return texto, []

    # Casa sem acento e recorta no original pela mesma posição, então a busca
    # precisa de um caractere para cada um do original: `…` sem acento vira três.
    def buscavel(t: str) -> str:
        return "".join(sem_acento(c)[:1] or c for c in t)

    trocados: list[str] = []
    # Do termo mais longo para o mais curto: senão "api" trocaria dentro de
    # "fast api" e a regra maior nunca chegaria a casar.
    for errado, certo in sorted(glossario.items(), key=lambda kv: -len(kv[0])):
        # `\b` não fecha em termo com espaço no meio ("fast api"); a fronteira
        # é montada à mão para funcionar nos dois casos.
        padrao = re.compile(
            rf"(?<![\w-]){re.escape(sem_acento(errado))}(?![\w-])", re.IGNORECASE
        )
        pedacos: list[str] = []
        fim = 0
        for m in padrao.finditer(buscavel(texto)):
            original = texto[m.start() : m.end()]
            if original != certo:
                trocados.append(f"{original} → {certo}")
            pedacos.append(texto[fim : m.start()])
            pedacos.append(certo)
            fim = m.end()
        if pedacos:
            pedacos.append(texto[fim:])
            texto = "".join(pedacos)

    return texto, sorted(set(trocados))


def limpar_fala(texto: str) -> str:
    """Tira muleta, palavra repetida e espaço duplo. Não mexe no conteúdo."""
    texto = _MULETAS.sub("", texto)
    texto = _REPETIDA.sub(r"\1", texto)
    return _ESPACOS.sub(" ", texto).strip()


# ── 1b. O ruído de vídeo ──────────────────────────────────────────

# Regra em código, e não no prompt da reescrita: ele também diz "NÃO resuma", e
# as duas instruções competem — o modelo cortava uma quantidade diferente a cada
# rodada. Frase a frase, para não perder o parágrafo quando o "se inscreve" vem
# grudado numa explicação.
#
# ## Esta lista é um vocabulário que cresce, como o glossário
#
# Cada canal tem as suas fórmulas; cada bloco abaixo traz o contra-exemplo real
# que o forçou a existir.
#
# O critério para entrar: fórmula fechada de vídeo, que não diz nada sobre a
# matéria. Frase que é *conselho de estudo* ("vão estudar um pouco", "ter um
# caderno organizado é importante") **fica**: é conteúdo. O que sai vai para a
# seção de revisão da nota, então um falso positivo é visível.
_RUIDO_DE_VIDEO = re.compile(
    r"("
    r"se inscrev|inscreva-se|clica(r|ndo)? (n)?o (bot[ãa]o|link|sininho)|"
    r"ativ(e|ar) o sininho|dá?( um)? like|deixa o like|deixe seu like|"
    r"curt(a|e|ir) o v[íi]deo|comenta a[íi]|deixe (seu|um) coment[áa]rio|"
    # "Compartilhe o vídeo pelo WhatsApp" — o `(esse|este)` não cobria "o".
    r"compartilh(e|a|em) (esse|este|o) v[íi]deo|"
    # "Manda aí para a prima, para o primo que quer estudar" — o mesmo pedido
    # sem a palavra "compartilhe".
    r"manda a[íi] (o v[íi]deo )?(para|pra)|"
    # patrocínio e venda. Exige o contexto de propaganda ("patrocinado por",
    # "vídeo patrocinado", "patrocínio deste canal"): `patrocinad` solto comeria
    # a definição de **patrocinador**, papel do consumidor de serviço na ITIL 4,
    # e o "patrocínio da alta direção" da governança.
    r"patrocinad[oa]s? (por|pel[oa])|v[íi]deo patrocinad|"
    r"patroc[íi]nio (deste?|desse|do nosso|da nossa) (v[íi]deo|canal)|"
    r"cupom|c[óo]digo de desconto|link na descri[çc][ãa]o|"
    r"link (abaixo|aqui embaixo)|oferta por tempo limitado|"
    r"assine (o|a|meu|minha) (canal|curso|newsletter|plano)|"
    # "Peçam lá no Instagram um resumo teórico que eu fiz" — venda de material
    # por fora, que na nota vira instrução para abrir outro app. O `pedir` e o
    # `manda o direct` entraram depois, da segunda aula: "vocês vão me pedir lá
    # pelo Instagram. Manda o direct no Instagram."
    r"(pe[çc]am?|pedir|sig(a|am)|me sig(a|am)|cham(a|e|em|ar)|manda) "
    r"(l[áa] |o direct |me )?(no|pelo) (instagram|insta|telegram|whats|face)|"
    r"manda o direct|"
    # saudação e abertura
    r"ol[áa],? (meus? )?(amigos|pessoal|gente)|aqui [ée] o (professor|prof)|"
    # "Professor Vaguinho aqui" — a ordem invertida escapou na segunda aula.
    r"(professor|prof)\.? \w+ aqui\b|"
    # "Bem-vindos ao canal Descomplicando RLM", sem "sejam" antes. O `ao canal|ao
    # v[íi]deo` mantém a regra fechada: "bem-vindo" solto pode ser conteúdo.
    r"sejam? bem[- ]vind|bem[- ]vind[oa]s? ao (meu )?(canal|v[íi]deo)|"
    # "Olá!" sozinho, uma frase inteira. Ancorado justo por ser curto demais.
    r"^\W*ol[áa]\W*$|"
    # A missão do canal, dita na abertura: "Meu compromisso é descomplicar a
    # matemática", "Apresento a vocês o nosso conteúdo de hoje".
    r"meu compromisso [ée]|apresento a voc[êe]s o (nosso|meu) conte[úu]do|"
    r"(para o|no) v[íi]deo de hoje,? eu (trouxe|vou)|"
    # despedida
    r"um (beijo|abra[çc]o) (grande )?(para|pra) voc[êe]s|"
    # "Um beijo grande." / "Um beijo grande e um abraço." — sem o "para vocês".
    r"^\W*um (beijo|abra[çc]o)( grande)?( e um (beijo|abra[çc]o)( grande)?)?\W*$|"
    r"at[ée] (a )?pr[óo]xima|fiquem (com deus|em paz)|"
    r"^\W*estamos juntos\W*$|"
    r"obrigado por (terem )?me assistir|"
    r"obrigado por (terem )?me assistido|por ter deixado eu entrar|"
    # "Obrigado pela audiência." fecha o vídeo e não diz nada da matéria.
    r"obrigado (pela|por sua) (audi[êe]ncia|aten[çc][ãa]o)|"
    r"desejo (essa|a sua|sua) aprova[çc][ãa]o|espero estar contribuindo|"
    # `!` faltava na classe, e "Tchau!" é como as duas aulas terminam.
    r"tchau[,.! ]*$|"
    # autopromoção e meta sobre o canal
    r"(meu|nosso) canal|(abrir|abri) (este|esse|meu|o meu) canal|"
    # "dando aula em pré-vestibular" — o antigo exigia "para|há" e um "anos"
    # depois, então a variante com "em" passava.
    r"d(ou|ando) aula (em|para|há|ha)|(meus|nossos) cursos online|"
    r"h[áa] mais de \d+ anos|"
    r"(esse|este) v[íi]deo (ficou|foi)|"
    # "No próximo vídeo eu…", "Nos próximos vídeos, ainda temos dois vídeos" e
    # "O próximo vídeo que eu voltar" — daí o `n?`, para o "o" sozinho.
    # A lista de verbos depois é o que protege a referência estrutural legítima
    # ("no próximo vídeo falaremos da Parte 2 dos conectivos"), que é conteúdo.
    r"\bn?(o|os) pr[óo]ximos? v[íi]deos?,? (eu|ainda|vamos|vou|n[óo]s|que)|"
    # `nosso` fica no formato estreito de origem. Aberto junto do `próximo`, ele
    # comia "para encerrar o nosso vídeo, vou para esse exemplo" — que é a
    # transição para um exercício resolvido, e levava o `### Exemplo Prático`.
    r"no nosso v[íi]deo eu"
    r")",
    re.IGNORECASE,
)

# Frase curta e sem conteúdo perto do ruído ("Vamos lá.", "Muito bem.") —
# só cai quando é vizinha de uma frase descartada, senão é conectivo legítimo.
_FRASE_OCA = re.compile(r"^\W*(vamos l[áa]|muito bem|beleza|ent[ãa]o t[áa])\W*$", re.IGNORECASE)


def limpar_ruido(texto: str) -> tuple[str, list[str]]:
    """Tira saudação, pedido de inscrição e despedida. Devolve o que saiu.

    O que sai vai para a nota, na seção de revisão: filtro que apaga em silêncio
    é filtro em que não dá para confiar — e um dia ele vai comer uma explicação
    que começava com "no próximo vídeo eu mostro como...".
    """
    frases = _FIM_DE_FRASE.split(texto)
    mantidas: list[str] = []
    removidas: list[str] = []

    for i, frase in enumerate(frases):
        if _RUIDO_DE_VIDEO.search(frase):
            removidas.append(frase.strip())
            continue
        vizinha_caiu = bool(removidas) and i > 0 and frases[i - 1].strip() in removidas
        if vizinha_caiu and _FRASE_OCA.match(frase):
            removidas.append(frase.strip())
            continue
        mantidas.append(frase)

    if removidas:
        logger.info(f"Ruído de vídeo: {len(removidas)} frase(s) descartada(s)")
    return _ESPACOS.sub(" ", " ".join(mantidas)).strip(), removidas


def limpar(
    texto: str, glossario: dict[str, str], *, formato: str = "estudo"
) -> tuple[str, list[str], list[str]]:
    """As três etapas de código, na ordem: glossário, muleta de fala, ruído.

    Existe como função porque agora há **dois** lugares que precisam desta
    sequência exata: `processar`, com o texto inteiro, e a gravação ao vivo, com
    um bloco de ~600 palavras que fechou no meio da aula.
    Duas cópias da sequência é como uma delas
    fica para trás no dia em que a quarta etapa aparecer.
    """
    texto, corrigidos = aplicar_glossario(texto, glossario)
    texto = limpar_fala(texto)
    if formato == "projeto":
        # "Tem que ter cupom", "chama no whats": em projeto isso é requisito.
        return texto, corrigidos, []
    texto, ruido = limpar_ruido(texto)
    return texto, corrigidos, ruido


# ── 2. Segmentação ────────────────────────────────────────────────


def blocos(texto: str, *, palavras: int = PALAVRAS_POR_BLOCO) -> list[str]:
    """Corta em blocos de ~N palavras, sempre no fim de uma frase."""
    if len(texto.split()) <= MINIMO_PARA_PARTIR:
        return [texto] if texto.strip() else []

    saida: list[str] = []
    atual: list[str] = []
    contador = 0
    for frase in _FIM_DE_FRASE.split(texto):
        atual.append(frase)
        contador += len(frase.split())
        if contador >= palavras:
            saida.append(" ".join(atual).strip())
            atual, contador = [], 0
    if atual:
        resto = " ".join(atual).strip()
        # Sobra minúscula gruda no bloco anterior em vez de virar seção órfã.
        if resto and saida and len(resto.split()) < palavras // 4:
            saida[-1] = f"{saida[-1]} {resto}"
        elif resto:
            saida.append(resto)
    return saida
