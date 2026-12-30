"""Transcrição bruta → nota de estudo que eu leio.

O Whisper devolve um bloco de texto corrido, sem pontuação confiável, com os
termos técnicos errados. Ninguém relê um muro de 6.000 palavras.

Seis etapas do bruto até a nota. **As três primeiras são código**, e essa
divisão é a decisão central do módulo: o que é padrão fechado o regex resolve
sempre igual, e o modelo fica só com o que exige ler.

1. **glossário** — "fast API" → "FastAPI", "pigvector" → "pgvector". Modelo
   corrigindo termo a termo inventa termo novo; tabela de substituição, não.
2. **ruído de vídeo** — saudação, "se inscreve no canal", despedida. Ver
   `limpar_ruido`.
3. **segmentação** — blocos de ~600 palavras. Com gravação, blocos de pedaços
   inteiros, que carregam o instante do vídeo.
4. **reescrita** (LLM, um bloco por vez) — pontua, organiza em subtítulos e põe
   definição, analogia e alerta em caixa; fato paralelo vira tabela.
   Não resume: transcrição resumida perde o detalhe pelo qual eu assisti.
5. **fichamento** (LLM, uma chamada) — título, resumo, destaques, tags e pasta.
6. **camada de estudo** (LLM, uma chamada) — mapa da aula, quadro de definições,
   pegadinhas e perguntas de recall. É o que se lê ao reabrir a nota; o corpo
   fica logo abaixo, inteiro, para quando a camada não bastar.

## Quando cada etapa acontece

- **arquivo, YouTube, reprocessar** — tudo de uma vez: `processar`.
- **gravação pela tela** — as etapas 1 a 4 rodam **durante a aula**, um bloco por
  vez (`limpar` + `reescrever_um`, chamados por `gravacao.py`), e ao apertar
  parar só sobra `juntar_blocos` + `catalogar`. A espera cai de minutos para
  cerca de um.

## Onde a nota mora

O modelo escolhe entre as pastas que existem no vault e eu confirmo na tela. Se
nenhuma trata do assunto, a nota vai para `_inbox` e a tela diz "assunto novo".
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from app.core.config import REPO_DATA_DIR
from app.core.llm import gateway
from app.core.llm.tipos import LLMErro
from app.core.logger import get_logger

logger = get_logger()

GLOSSARIO_PADRAO = REPO_DATA_DIR / "glossario.json"

# Relativa ao vault. Está no `.gitignore` do Second Brain, que é público.
PASTA_PROJETOS = "Pessoal/Projeto"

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


@dataclass(slots=True)
class Estudo:
    """A camada de revisão — o que eu leio quando NÃO vou reler a aula inteira.

    O fichamento responde "que nota é esta"; isto responde "como eu reviso
    isto". São coisas diferentes e por isso são duas chamadas: o fichamento
    decide pasta e título, e falhar nele é a nota não ter onde morar. Aqui,
    falhar é a nota sair sem a camada — e continuar inteira.
    """

    # `{tempo, assunto, peso}` — o índice da aula, ancorado nas marcas `⏱` que
    # já existem no corpo. É o que devolve o "onde é que ele falou disso".
    mapa: list[dict] = field(default_factory=list)
    # `{termo, definicao}` — as definições soltas do corpo, lado a lado. Numa
    # aula de framework é isto que a banca cobra literalmente.
    definicoes: list[dict] = field(default_factory=list)
    # O que se confunde: par trocado, "não é X, é Y", número que muda entre
    # versões. Sai do que a aula marcou, não do que o modelo acha.
    pegadinhas: list[str] = field(default_factory=list)
    # Os que citam número ou vocabulário ausente do corpo — marcados, não
    # apagados, pela mesma razão dos destaques suspeitos.
    pegadinhas_suspeitas: list[str] = field(default_factory=list)
    # `{pergunta, resposta}` — recall ativo. A resposta fica atrás de
    # caixa fechada para a pergunta não vir com o gabarito colado.
    teste: list[dict] = field(default_factory=list)


@dataclass(slots=True)
class Plano:
    """O que a nota de projeto tem no lugar da camada de estudo."""

    objetivo: str = ""
    requisitos: list[str] = field(default_factory=list)
    ferramentas: list[str] = field(default_factory=list)
    # `{etapa, tarefas}`, na ordem de execução.
    etapas: list[dict] = field(default_factory=list)
    prazos: list[str] = field(default_factory=list)
    cuidados: list[str] = field(default_factory=list)
    duvidas: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Nota:
    fichamento: Fichamento
    corpo: str
    corrigidos: list[str] = field(default_factory=list)
    # Vai para a nota: filtro que apaga em silêncio não é confiável.
    ruido: list[str] = field(default_factory=list)
    caminho: Path | None = None
    # `None` quando a chamada falhou: a nota sai sem a camada, não sai errada.
    estudo: Estudo | None = None
    formato: str = "estudo"         # estudo | projeto
    plano: Plano | None = None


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


def _sem_acento(t: str) -> str:
    t = unicodedata.normalize("NFKD", t.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def aplicar_glossario(texto: str, glossario: dict[str, str]) -> tuple[str, list[str]]:
    """Troca os termos errados e devolve o que foi trocado.

    Ignora acento e caixa na hora de casar, mas escreve o termo exatamente como
    está no glossário: "Fast Api", "fast api" e "fastapi" viram todos "FastAPI".
    """
    if not glossario:
        return texto, []

    trocados: list[str] = []
    # Do termo mais longo para o mais curto: senão "api" trocaria dentro de
    # "fast api" e a regra maior nunca chegaria a casar.
    for errado, certo in sorted(glossario.items(), key=lambda kv: -len(kv[0])):
        # `\b` não fecha em termo com espaço no meio ("fast api"); a fronteira
        # é montada à mão para funcionar nos dois casos.
        padrao = re.compile(
            rf"(?<![\w-]){re.escape(_sem_acento(errado))}(?![\w-])", re.IGNORECASE
        )
        # Casa sem acento e recorta no texto original pela mesma posição:
        # `_sem_acento` preserva o comprimento, então os índices valem nos dois.
        pedacos: list[str] = []
        fim = 0
        for m in padrao.finditer(_sem_acento(texto)):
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


# ── 3. Reescrita (LLM) ────────────────────────────────────────────

PROMPT_BLOCO = """\
Abaixo está um trecho de TRANSCRIÇÃO AUTOMÁTICA de um vídeo/aula sobre "{tema}".
Ela veio sem pontuação confiável e com marcas de fala.

Sua tarefa é transformar a fala em MATERIAL DE ESTUDO no Obsidian: didático,
bonito e completo. Escreva como um bom livro-texto ensinaria o MESMO conteúdo a
quem vai ler daqui a três meses, sem o vídeo do lado. Não é resumo e também não
é transcrição: é a explicação do professor, bem escrita.

DIDÁTICA:
- abra cada assunto dizendo em uma frase o que é e para que serve, quando a aula
  disser isso; depois o detalhe, depois o exemplo;
- troque a narração de tela ("vou clicar aqui", "aperto F5", "olha ali") pelo que
  ela mostra: o passo, o comando e o resultado obtido;
- ligue as ideias ("por isso", "já o", "ao contrário de") para o texto ensinar em
  sequência, e não virar frases soltas.

FORMA:
- separe em parágrafos curtos;
- crie subtítulos `##` quando o assunto virar;
- transforme enumeração falada ("primeiro... segundo...") em lista com `-`;
- coloque `código`, comandos e nomes de arquivo em crase;
- comando ou código que a aula escreve vai em bloco cercado com a linguagem
  (```sql, ```python), uma instrução por linha, só com o que foi dito;
- PROCESSO com etapas ou decisão vira diagrama ```mermaid simples (`flowchart LR`,
  até 7 nós, rótulo entre aspas) quando o desenho ajudar mais que a lista;
- tire a muleta de fala: "né", "então", "pessoal", "entenderam?", "joia?",
  "reparou?", "beleza?", a repetição e a correção de fala.

ESTUDO — aplique quando o trecho pedir, nunca à força:
- DEFINIÇÃO que o professor enuncia vira caixa, com o termo no título:
  > [!definicao] Ativo
  > Qualquer componente com valor financeiro que possa contribuir para a
  > entrega de um produto ou serviço de TI.
- ANALOGIA ou exemplo longo vira caixa, para não se perder no meio da prosa:
  > [!exemplo] A analogia do ar-condicionado
  > O aparelho é o produto; a climatização é o serviço.
- na caixa, TODA linha começa com `> ` — a do título e as de dentro. Linha de
  caixa sem `> ` não vira caixa, vira texto solto com um colchete.
- FATOS PARALELOS viram tabela de Markdown: linha do tempo, versões, etapas
  numeradas, comparação entre dois conceitos, vantagem × desvantagem.
- ALERTA do professor ("isso cai em prova", "cuidado", "não confunda") vira:
  > [!atenção] O texto do alerta.
- na primeira vez que um termo é definido, deixe-o em **negrito** no parágrafo.

REGRAS DURAS:
- NÃO resuma, NÃO corte exemplo, NÃO encurte explicação. Exercício resolvido,
  definição e macete ficam INTEIROS. Só podem sumir a muleta, a repetição e a
  narração de tela; toda informação da aula continua no texto.
- Caixa e tabela REORGANIZAM o que foi dito — não são resumo. Nada pode sumir
  do texto por ter virado caixa ou tabela.
- No máximo 3 caixas neste trecho. Caixa em tudo destaca tanto quanto caixa em
  nada, e a tabela só vale quando as linhas realmente se comparam.
- NÃO acrescente informação que não está no trecho. Se uma palavra ou
  trecho ficou incompreensível, reescreva a frase sem ele, ou deixe a frase de
  fora se ela perder o sentido. Não adivinhe o que foi dito e não deixe marca
  no texto ("[inaudível]", "trecho incompreensível"): a nota é para revisão.
- NÃO invente número, nome de biblioteca nem versão.
- Responda só com o texto reescrito, sem comentário seu.
{contexto}
TRECHO:
{trecho}

TEXTO REESCRITO:"""


PROMPT_BLOCO_PROJETO = """\
Abaixo está um trecho de TRANSCRIÇÃO AUTOMÁTICA de uma conversa ou explicação
sobre um PROJETO que eu vou executar ("{tema}"). Ela veio sem pontuação confiável
e com marcas de fala.

Reescreva como documentação de projeto no Obsidian: clara, direta e completa,
para eu consultar enquanto executo. Não é aula e não é resumo.

FORMA:
- parágrafos curtos, com subtítulos `##` quando o assunto virar;
- instrução do que fazer vira lista, na ordem de execução, com verbo no infinitivo;
- comando, código, nome de arquivo, tela e campo em crase; código dito vai em
  bloco cercado com a linguagem;
- comparação entre opções vira tabela; fluxo com decisão pode virar diagrama
  ```mermaid simples (`flowchart LR`, até 7 nós, rótulo entre aspas);
- alerta ou restrição vira caixa, com `> ` em TODA linha:
  > [!atenção] O texto do alerta.
- tire só muleta de fala, repetição e conversa fiada.

REGRAS DURAS:
- NÃO resuma. Requisito, regra de negócio, número, prazo, nome, exemplo e motivo
  de cada decisão ficam INTEIROS.
- NÃO acrescente passo, ferramenta ou recomendação que não foi dita.
- Separe o que foi decidido do que foi só cogitado ("talvez", "pode ser").
- Se a pessoa mudou de ideia no trecho, vale a última versão; diga que mudou.
- NÃO adivinhe palavra incompreensível nem invente número, nome ou versão.
- Responda só com o texto reescrito, sem comentário seu.
{contexto}
TRECHO:
{trecho}

TEXTO REESCRITO:"""


# ── O bloco anterior, para o corte não virar erro ─────────────────
#
# O corte de 600 palavras não respeita frase. Reescrito sozinho, um bloco abre
# com meia frase órfã, ou pior: "O `Keras` é o mais conhecido", quando o sujeito,
# dito no bloco anterior, era o ImageNet. O modelo preenche o que falta com o
# assunto da vizinhança, e a nota **afirma o que a aula não disse**.
#
# Sessenta palavras de cauda custam ~80 tokens e tiram dele a necessidade de
# adivinhar.
PALAVRAS_DE_CONTEXTO = 60


# O contexto acaba no meio de uma frase, e o modelo às vezes abre a resposta com
# reticências para sinalizar a emenda. Na nota elas caem logo abaixo de um
# carimbo `⏱ 05:40`, onde não sinalizam nada — o carimbo já diz que é
# continuação. Tirar aqui é determinístico; pedir no prompt seria mais uma regra
# para o modelo desobedecer de vez em quando.
_ABERTURA_RETICENTE = re.compile(r"^\s*(?:\.{2,}|…)\s*")


def _cauda(texto: str, palavras: int = PALAVRAS_DE_CONTEXTO) -> str:
    return " ".join(texto.split()[-palavras:])


def _secao_contexto(anterior: str | None) -> str:
    """A seção do prompt que mostra o fim do bloco anterior. Vazia no bloco 1."""
    if not anterior or not anterior.strip():
        return ""
    return (
        "\nCOMO O TRECHO ANTERIOR TERMINOU (contexto — não é para reescrever;\n"
        "só o final dele está aqui, o começo foi omitido de propósito):\n"
        f"{_cauda(anterior)}\n"
        "\nREGRAS DO CONTEXTO:\n"
        "- A primeira frase do TRECHO provavelmente começa cortada no meio: o corte\n"
        "  entre trechos não respeita frase. Emende-a com o que veio acima.\n"
        "- Se o TRECHO abrir com pronome ou superlativo solto (\"é o mais...\"), o\n"
        "  sujeito está no contexto. Use AQUELE — não escolha outro assunto do\n"
        "  trecho para ser o sujeito.\n"
        "- Para a primeira frase fechar sozinha, você PODE retomar nela o sujeito que\n"
        "  ficou no contexto. O que não pode é reescrever o contexto inteiro: fora\n"
        "  essa emenda, sua resposta cobre só o TRECHO.\n"
    )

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


_TITULO_MD = re.compile(r"^(#{1,5})(\s)", re.MULTILINE)


def _aninhar_titulos(texto: str) -> str:
    """`## Conectivos` → `### Conectivos`, para caberem dentro de `## Conteúdo`.

    O modelo escreve `##`, que no documento final fica no mesmo nível de
    "Para lembrar" e "Conteúdo" — o índice do Obsidian mostra os assuntos da
    aula como irmãos das seções da nota, e uma aula com dez subtítulos vira uma
    lista chapada de treze itens sem hierarquia.
    """
    # Pedaço ímpar é bloco cercado: lá dentro `# x` é comentário, não título.
    partes = texto.split("```")
    partes[::2] = [_TITULO_MD.sub(r"\1#\2", p) for p in partes[::2]]
    return "```".join(partes)


async def reescrever_um(
    trecho: str,
    *,
    tema: str,
    indice: int,
    anterior: str | None = None,
    formato: str = "estudo",
) -> str:
    """Um bloco, sozinho. Falhar aqui devolve o trecho cru — nunca perdido.

    Público porque é o ponto de entrada da reescrita ao vivo: a gravação fecha um
    bloco no minuto 5 da aula e chama isto ali mesmo, enquanto o vídeo continua
    rodando. `reescrever` é o laço em cima dele,
    para quem tem o texto inteiro de uma vez (arquivo, YouTube).

    `anterior` é o bloco **cru** que veio antes — cru, e não o já reescrito,
    porque é o cru que continua literalmente na primeira frase deste. Só a cauda
    entra no prompt; ver `PALAVRAS_DE_CONTEXTO`. `None` no primeiro bloco, que
    não tem nada antes dele.
    """
    modelo_de_prompt = PROMPT_BLOCO_PROJETO if formato == "projeto" else PROMPT_BLOCO
    try:
        r = await gateway.gerar(
            modelo_de_prompt.format(
                tema=tema, trecho=trecho, contexto=_secao_contexto(anterior)
            ),
            tarefa="redigir",
            agente=f"conhecimento.transcricao.bloco{indice}",
            temperatura=0.3,
        )
        texto = _ABERTURA_RETICENTE.sub("", (r.texto or "").strip())
    except LLMErro as e:
        logger.warning(f"Bloco {indice} sem LLM ({type(e).__name__}); fica cru.")
        return trecho

    # O guarda que importa: modelo que resume devolve 20% do tamanho, e aí o bruto
    # é melhor — perder formatação é reversível, perder conteúdo não. A folga até
    # 40% é porque tirar narração de tela encurta muito uma aula prática.
    if len(texto.split()) < len(trecho.split()) * 0.40:
        logger.warning(
            f"Bloco {indice}: o modelo resumiu ({len(texto.split())} de "
            f"{len(trecho.split())} palavras); mantendo o texto original."
        )
        return trecho
    return _aninhar_titulos(_consertar_caixas(texto))


# `> [!exemplo] Título` — com ou sem o `>` que o modelo esquece.
_ABRE_CAIXA = re.compile(r"^\s*(?:>\s*)?\[!([^\]\s]+)\]")


def _consertar_caixas(texto: str) -> str:
    """Devolve o `> ` que o modelo come no meio da caixa.

    O prompt pede a caixa inteira com `> ` em toda linha, e às vezes o modelo
    esquece. Aí o Obsidian não desenha nada: a linha vira texto solto começando
    por `[!exemplo]`, pior do que não ter pedido caixa nenhuma.

    A caixa termina na primeira linha em branco. Continuar até lá e não até o
    fim do parágrafo seguinte é o que impede a correção de engolir o texto que
    vem depois — e coincide com a continuação preguiçosa do blockquote no
    CommonMark.
    """
    saida: list[str] = []
    dentro = False
    for linha in texto.split("\n"):
        if not linha.strip():
            dentro = False
            saida.append(linha)
            continue
        if _ABRE_CAIXA.match(linha):
            dentro = True
        elif not dentro:
            saida.append(linha)
            continue
        nua = linha.lstrip()
        if not nua.startswith(">"):
            saida.append(f"> {nua}")
            continue
        # O outro escorregão: o corpo da caixa escrito como citação dentro dela,
        # `> > texto`, que o Obsidian desenha como citação dentro do callout. Um
        # nível só é desfeito; `> > >` seria aninhamento deliberado e fica.
        sem_nivel = _NIVEL_EXTRA.sub("> ", nua, count=1)
        saida.append(sem_nivel)
    return "\n".join(saida)


# `> > texto` ou `>> texto` — exatamente um nível a mais, e não dois.
_NIVEL_EXTRA = re.compile(r"^>\s*>\s(?!>)")


def blocos_com_tempo(
    marcas: list[tuple[int, str]], *, palavras: int = PALAVRAS_POR_BLOCO
) -> list[tuple[int, str]]:
    """`[(segundo, texto)]` — blocos montados a partir dos pedaços gravados.

    Quando a transcrição veio de uma gravação, cada pedaço sabe em que instante
    do vídeo começou. Agrupando **pedaços inteiros** em vez de cortar por frase,
    cada bloco herda um instante exato — e é isso que permite carimbar a nota
    com `⏱ 08:20`, que é o que me faz conseguir voltar na fonte para rever.
    """
    saida: list[tuple[int, str]] = []
    atual: list[str] = []
    inicio = marcas[0][0] if marcas else 0
    contador = 0

    for segundo, texto in marcas:
        if not atual:
            inicio = segundo
        atual.append(texto)
        contador += len(texto.split())
        if contador >= palavras:
            saida.append((inicio, " ".join(atual).strip()))
            atual, contador = [], 0
    if atual:
        saida.append((inicio, " ".join(atual).strip()))
    return saida


def relogio(segundo: int) -> str:
    return f"{segundo // 60:02d}:{segundo % 60:02d}"


def juntar_blocos(prontos: list[tuple[int | None, str]]) -> str:
    """Os blocos já reescritos viram o corpo da nota, na ordem, carimbados.

    Separado do laço da reescrita porque a gravação ao vivo chega aqui com os
    blocos **prontos há vários minutos** — cada um reescrito no instante em que
    fechou — e só precisa da montagem.

    O carimbo é decidido aqui, e não quando o bloco é reescrito, por causa da
    regra do primeiro: `⏱ 00:00` só entra se houver um segundo bloco depois. Ao
    vivo isso não se sabe no minuto 5; na montagem, sim.
    """
    saida = []
    for segundo, texto in prontos:
        if segundo is not None and (segundo > 0 or len(prontos) > 1):
            texto = f"`⏱ {relogio(segundo)}`\n\n{texto}"
        saida.append(texto)
    return "\n\n".join(saida)


async def reescrever(
    texto: str, *, tema: str, marcas: list[tuple[int, str]] | None = None
) -> str:
    """A transcrição inteira, bloco a bloco, na ordem.

    O caminho de quem tem o texto todo de uma vez: `--arquivo`, `--sem-llm` e o
    reprocessamento de uma nota que já está no vault. A gravação pela tela não
    passa mais por aqui — ela reescreve bloco a bloco durante a própria aula.

    Com `marcas`, cada bloco entra na nota precedido do instante do vídeo em que
    ele começa. Sem elas (arquivo, YouTube), a nota sai sem carimbo — é melhor
    não ter timestamp do que ter um chutado.
    """
    partes: list[tuple[int | None, str]]
    if marcas:
        partes = [(s, t) for s, t in blocos_com_tempo(marcas)]
    else:
        partes = [(None, b) for b in blocos(texto)]

    logger.info(f"Reescrevendo {len(partes)} bloco(s) de transcrição...")
    prontos: list[tuple[int | None, str]] = []
    for i, (segundo, bloco) in enumerate(partes, start=1):
        anterior = partes[i - 2][1] if i > 1 else None
        prontos.append(
            (segundo, await reescrever_um(bloco, tema=tema, indice=i, anterior=anterior))
        )
        logger.info(f"  bloco {i}/{len(partes)} pronto")
    return juntar_blocos(prontos)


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
        tags=_tags_limpas(dado.get("tags"), tema),
        pasta=_pasta_escolhida(dado.get("pasta"), pastas, proximos),
        perguntas=[str(p).strip() for p in (dado.get("perguntas") or [])][:5],
        relacionadas=[v.wikilink for v in proximos[:4]],
    )


# ── 6. Camada de estudo (LLM) ─────────────────────────────────────
#
# Por que é uma chamada separada, e não mais quatro campos no fichamento: o
# fichamento decide pasta, título e tags — se ele quebrar, a nota não tem onde
# morar. A camada de estudo é enfeite útil: quebrar aqui tem que custar a
# camada, não a nota. Prompt grande vira JSON inválido com mais frequência, e
# juntar os dois faria o risco do maior derrubar o menor.

SCHEMA_ESTUDO = {
    "type": "object",
    # `required` explícito, e só com `teste`, porque `_validar_schema` promove
    # todo `properties` a obrigatório quando não há `required` — e três das
    # quatro seções podem faltar com razão: aula sem marca `⏱` não tem mapa,
    # aula que não define nada não tem quadro, e "sem pegadinha" é a resposta
    # certa na maioria das aulas. Exigir as quatro gastava três tentativas para
    # depois jogar a camada inteira fora por causa de uma lista vazia.
    "required": ["teste"],
    "properties": {
        "mapa": {"type": "array"},
        "definicoes": {"type": "array"},
        "pegadinhas": {"type": "array"},
        "teste": {"type": "array"},
    },
}

PROMPT_ESTUDO = """\
Abaixo está uma nota de estudo já organizada, feita da transcrição de uma aula
sobre "{tema}". Eu já assisti à aula. O que eu quero agora é a superfície de
REVISÃO: o que eu leio quando não vou reler a aula inteira.

Monte quatro coisas, todas tiradas EXCLUSIVAMENTE do texto abaixo.

1. MAPA — o índice da aula. Use SOMENTE os tempos que aparecem no texto marcados
   como `⏱ MM:SS`; não invente tempo e não recalcule nenhum.

   O assunto tem até 6 palavras e resume o trecho INTEIRO, do primeiro ao último
   parágrafo dele — não o último tópico nem o mais chamativo. Se o trecho cobre
   utilidade, garantia, governança e risco, o assunto é "Definições de serviço e
   governança", não "Risco".

   O peso ordena o que reler primeiro, então ele só serve se separar:
   - "alto"  → o professor disse que cai em prova / que a banca cobra
   - "medio" → definição, número ou sigla que dá para cobrar, sem ele ter dito
   - "baixo" → contexto, história, analogia, recado de curso
   NO MÁXIMO METADE das linhas pode ser "alto". Se tudo for alto, nada é.

2. DEFINICOES — os termos que a aula DEFINE, com a definição do jeito que ela
   deu. Copie a definição da aula, encurtando só o que for muleta de fala.
   Se a aula não define nada formalmente, devolva lista vazia.

3. PEGADINHAS — o que se confunde. Só entra o que o texto sustenta:
   par que troca de lugar, "não é X, é Y", número que muda entre versões,
   o que saiu ou entrou de uma versão para outra.
   SIM: "A ITIL 4 não tem mais ciclo de vida de serviço; isso era da V3"
   SIM: "V2 tinha 7 livros; a V3 2011 tem 5"
   NÃO: "Preste atenção nas versões"   ← isso é recado, não pegadinha
   Vazio é resposta melhor que pegadinha inventada.

4. TESTE — 4 a 6 perguntas de recall com a resposta. Pergunta curta, resposta
   de uma a três frases, ambas em cima do que o texto diz. Nada de "o que você
   achou" nem pergunta cuja resposta não esteja no texto.

Escreva em português. Use os SÍMBOLOS direto (¬ ∧ ∨ → ↔ ∀ ∃), nunca LaTeX com
barra invertida: numa string JSON "\\neg" vira quebra de linha e invalida tudo.

NOTA:
{corpo}

Responda só com este JSON:

{{
  "mapa": [{{"tempo": "MM:SS", "assunto": "<até 6 palavras>", "peso": "alto|medio|baixo"}}],
  "definicoes": [{{"termo": "<o termo>", "definicao": "<como a aula definiu>"}}],
  "pegadinhas": ["<afirmação que separa o que se confunde>"],
  "teste": [{{"pergunta": "<pergunta curta>", "resposta": "<1 a 3 frases>"}}]
}}

JSON:"""

# Os tempos que o corpo realmente tem. O modelo erra tempo com facilidade — ele
# interpola um `08:00` que soa plausível entre o `04:40` e o `09:20` — e um
# índice que aponta para um instante inexistente é pior que não ter índice.
_MARCA_TEMPO = re.compile(r"⏱\s*(\d{1,2}:\d{2})")

_PESOS = {"alto": "▪▪▪", "medio": "▪▪", "médio": "▪▪", "baixo": "▪"}


def _linhas_do_mapa(bruto, corpo: str) -> list[dict]:
    """Só as linhas cujo tempo existe no corpo, na ordem em que ele aparece."""
    validos = list(dict.fromkeys(_MARCA_TEMPO.findall(corpo)))
    if not validos or not isinstance(bruto, list):
        return []
    por_tempo: dict[str, str] = {}
    for item in bruto:
        if not isinstance(item, dict):
            continue
        tempo = str(item.get("tempo", "")).strip()
        assunto = latex_para_simbolo(str(item.get("assunto", ""))).strip()
        if tempo in validos and assunto and tempo not in por_tempo:
            peso = str(item.get("peso", "")).strip().lower()
            por_tempo[tempo] = "|".join((assunto, _PESOS.get(peso, "▪▪")))
    # A ordem é a do corpo, não a que o modelo devolveu: o mapa é um índice, e
    # índice fora de ordem faz procurar duas vezes.
    return [
        {"tempo": t, "assunto": por_tempo[t].split("|")[0], "peso": por_tempo[t].split("|")[1]}
        for t in validos
        if t in por_tempo
    ]


def _pares(bruto, chaves: tuple[str, str], limite: int) -> list[dict]:
    """Lista de `{a, b}` com os dois lados preenchidos — o resto cai fora."""
    a, b = chaves
    saida: list[dict] = []
    for item in bruto if isinstance(bruto, list) else []:
        if not isinstance(item, dict):
            continue
        x = latex_para_simbolo(str(item.get(a, ""))).strip()
        y = latex_para_simbolo(str(item.get(b, ""))).strip()
        if x and y:
            saida.append({a: x, b: y})
    return saida[:limite]


async def estudar(corpo: str, *, tema: str) -> Estudo | None:
    """Nota pronta → camada de revisão. `None` quando o LLM não colabora.

    Recebe o corpo **inteiro**, e não a amostra que o fichamento usa: o mapa
    precisa enxergar o último bloco para ter a última linha, e a pegadinha
    típica ("mudou da V3 para a 4") mora justamente entre dois blocos distantes.
    """
    try:
        r = await gateway.gerar(
            PROMPT_ESTUDO.format(tema=tema, corpo=corpo),
            tarefa="compreender",
            agente="conhecimento.transcricao.estudo",
            json_schema=SCHEMA_ESTUDO,
            # Mesma razão do fichamento: aqui não se quer variedade, se quer a
            # mesma leitura da mesma aula toda vez que eu reprocessar.
            temperatura=0.1,
            # Uma tentativa, e não as três do padrão. JSON ruim aqui custa uma
            # seção que a nota vive sem — mas cada tentativa gasta crédito do
            # circuit breaker (`_registrar_falha` roda também em `JSONInvalido`),
            # e três seguidas ABREM o circuito do modelo por 5 minutos. Seria a
            # camada opcional derrubando o fichamento da próxima nota.
            max_tentativas=1,
        )
        dado = r.json if isinstance(r.json, dict) else {}
    except LLMErro as e:
        logger.warning(f"Camada de estudo sem LLM ({type(e).__name__}); nota sai sem ela.")
        return None

    # A pegadinha passa pelo mesmo teste de âncora do destaque: ela é o tipo de
    # frase que o modelo mais sabe de cor ("a V3 tinha 5 livros") e mais erra
    # quando a aula falou outro número.
    pegadinhas, suspeitas = ancorar(
        [p for p in (latex_para_simbolo(str(x)).strip() for x in (dado.get("pegadinhas") or [])) if p][:6],
        corpo,
    )
    estudo = Estudo(
        mapa=_linhas_do_mapa(dado.get("mapa"), corpo),
        definicoes=_pares(dado.get("definicoes"), ("termo", "definicao"), 10),
        pegadinhas=pegadinhas,
        pegadinhas_suspeitas=suspeitas,
        teste=_pares(dado.get("teste"), ("pergunta", "resposta"), 6),
    )
    if not any((estudo.mapa, estudo.definicoes, estudo.pegadinhas, estudo.teste)):
        logger.warning("Camada de estudo veio vazia depois da conferência; nota sai sem ela.")
        return None
    logger.info(
        f"Camada de estudo: {len(estudo.mapa)} linha(s) de mapa, "
        f"{len(estudo.definicoes)} definição(ões), {len(estudo.pegadinhas)} pegadinha(s), "
        f"{len(estudo.teste)} pergunta(s)."
    )
    return estudo


# ── 6b. O plano, quando a transcrição é de um projeto (LLM) ───────

SCHEMA_PROJETO = {
    "type": "object",
    "required": ["titulo", "resumo", "etapas"],
    "properties": {
        "titulo": {"type": "string"},
        "resumo": {"type": "string"},
        "tags": {"type": "array"},
        "objetivo": {"type": "string"},
        "requisitos": {"type": "array"},
        "ferramentas": {"type": "array"},
        "etapas": {"type": "array"},
        "prazos": {"type": "array"},
        "cuidados": {"type": "array"},
        "duvidas": {"type": "array"},
    },
}

PROMPT_PROJETO = """\
Abaixo está a transcrição organizada de uma explicação sobre um projeto que EU
vou executar ("{tema}"). Monte o plano que eu vou seguir, tirado EXCLUSIVAMENTE
do texto. O que o texto não diz não vira requisito nem tarefa: vira dúvida.

TAGS QUE JÁ EXISTEM NO VAULT (reaproveite quando servir):
{tags}

TEXTO:
{corpo}

Responda só com este JSON, em português. Lista sem conteúdo no texto fica vazia:

{{
  "titulo": "<nome curto e específico do projeto>",
  "resumo": "<2 a 3 frases: o que é o projeto e para quem>",
  "tags": ["<3 a 6 tags em minúsculo-com-hifen>"],
  "objetivo": "<o resultado que tem que existir no fim>",
  "requisitos": ["<o que o projeto precisa ter ou respeitar, um por item>"],
  "ferramentas": ["<tecnologia, serviço ou material citado, e para que serve aqui>"],
  "etapas": [{{"etapa": "<nome da etapa>",
              "tarefas": ["<ação concreta, com verbo no infinitivo>"]}}],
  "prazos": ["<data, prazo ou valor citado, e a que se refere>"],
  "cuidados": ["<alerta, restrição ou erro a evitar que foi dito>"],
  "duvidas": ["<o que ficou ambíguo, só cogitado ou faltando, em forma de pergunta>"]
}}

As etapas vão na ordem de execução e cobrem TUDO que foi pedido, até o fim do texto.

JSON:"""


def _textos(bruto) -> list[str]:
    itens = bruto if isinstance(bruto, list) else []
    return [t for t in (" ".join(str(x).split()) for x in itens) if t]


async def planejar(
    corpo: str, *, tema: str, raiz_vault: Path, corrigidos: list[str] | None = None
) -> Nota:
    """Corpo já reescrito → nota de projeto, com o plano de execução.

    Sem LLM isto levanta: o plano é o motivo da nota, e quem chama já avisa na
    tela e guarda o corpo.
    """
    r = await gateway.gerar(
        PROMPT_PROJETO.format(
            tema=tema, corpo=corpo, tags=", ".join(tags_do_vault(raiz_vault)[:60]) or "(nenhuma)"
        ),
        tarefa="compreender",
        agente="conhecimento.transcricao.projeto",
        json_schema=SCHEMA_PROJETO,
        temperatura=0.1,
    )
    dado = r.json if isinstance(r.json, dict) else {}
    etapas = dado.get("etapas")
    return Nota(
        fichamento=Fichamento(
            titulo=" ".join(str(dado.get("titulo") or tema).split())[:120],
            resumo=" ".join(str(dado.get("resumo") or "").split()),
            tags=_tags_limpas(dado.get("tags"), tema),
            pasta=PASTA_PROJETOS,
        ),
        corpo=corpo,
        corrigidos=corrigidos or [],
        formato="projeto",
        plano=Plano(
            objetivo=" ".join(str(dado.get("objetivo") or "").split()),
            requisitos=_textos(dado.get("requisitos")),
            ferramentas=_textos(dado.get("ferramentas")),
            etapas=[
                {"etapa": str(e.get("etapa") or "Etapa"), "tarefas": _textos(e.get("tarefas"))}
                for e in (etapas if isinstance(etapas, list) else [])
                if isinstance(e, dict)
            ],
            prazos=_textos(dado.get("prazos")),
            cuidados=_textos(dado.get("cuidados")),
            duvidas=_textos(dado.get("duvidas")),
        ),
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
        texto = _ESPACOS.sub(" ", " ".join(latex_para_simbolo(d).split())).strip()
        # Curto demais é rótulo ("Tabela verdade"), não afirmação.
        if len(texto) < 25 or _DESTAQUE_VAZIO.match(texto) or _DESTAQUE_VAGO.search(texto):
            continue
        if texto not in saida:
            saida.append(texto)
    return saida[:5]


def _tags_limpas(bruto, tema: str) -> list[str]:
    """`minúsculo-com-hífen`, sem `#`, sem repetido, no máximo 7."""
    saida: list[str] = []
    for t in bruto or []:
        nu = _sem_acento(str(t)).strip().lstrip("#")
        nu = _encurtar_tag(re.sub(r"[^a-z0-9]+", "-", nu).strip("-"))
        if nu and nu not in saida:
            saida.append(nu)
    if not saida:
        base = re.sub(r"[^a-z0-9]+", "-", _sem_acento(tema)).strip("-")
        saida = [base[:32]] if base else ["transcricao"]
    return saida[:7]


# ── 4. A nota no disco ────────────────────────────────────────────


def nome_de_arquivo(titulo: str) -> str:
    """`titulo-da-nota.md` — previsível, sem data no nome.

    Sem timestamp de propósito: o nome do arquivo é o que aparece no wikilink e
    no resultado de busca, e `2026-08-16-1432` ali não ajuda ninguém a decidir
    se é a nota certa. A data mora no frontmatter, que é onde se filtra.
    """
    nu = _sem_acento(titulo)
    nu = re.sub(r"[^a-z0-9]+", "-", nu).strip("-")
    return (nu[:80] or "transcricao") + ".md"


def escapar(texto: str) -> str:
    """Escapa `<` e `[` soltos, fora de crase; `[[link]]` fica como está.

    Um `<>` ou `<=` solto faz o editor do Obsidian perder a formatação do resto
    da nota, e `[UAI]` vira link.
    """
    partes = re.split(r"(`[^`]*`|\[\[[^\]]*\]\])", texto)
    partes[::2] = [re.sub(r"(?<!\\)([<\[])", r"\\\1", p) for p in partes[::2]]
    return "".join(partes)


def caixa_dobravel(tipo: str, titulo: str, corpo: str) -> list[str]:
    """Caixa fechada do Obsidian. `<details>` aparece como tag crua na edição."""
    return [
        f"> [!{tipo}]- {' '.join(titulo.split())}",
        *[f"> {linha}".rstrip() for linha in corpo.strip().split("\n")],
        "",
    ]


def _secoes_de_estudo(e: Estudo | None) -> list[str]:
    """Mapa, definições, pegadinhas e teste — a superfície de revisão.

    Fica **antes** do `## Conteúdo` e o deixa intacto: abrir a nota cai na
    camada de estudo, e a transcrição continua inteira logo abaixo para quando
    a camada não bastar. Seção sem conteúdo não é desenhada — cabeçalho vazio
    dá a impressão de que faltou algo.
    """
    if e is None:
        return []
    p: list[str] = []

    if e.mapa:
        p += [
            "## Mapa da aula",
            "",
            "| Assunto | Prova |",
            "|---|---|",
            *[f"| {escapar(i['assunto'])} | {i['peso']} |" for i in e.mapa],
            "",
            "> [!nota] `▪▪▪` a aula disse que cai · `▪▪` dá para cobrar · `▪` contexto",
            "",
        ]

    if e.definicoes:
        p += [
            "## Quadro de definições",
            "",
            "| Termo | Como a aula definiu |",
            "|---|---|",
            # O pipe dentro da célula fecharia a coluna no meio da definição.
            *[
                f"| **{escapar(d['termo']).replace('|', '/')}** "
                f"| {escapar(d['definicao']).replace('|', '/')} |"
                for d in e.definicoes
            ],
            "",
        ]

    if e.pegadinhas or e.pegadinhas_suspeitas:
        p += ["## Pegadinhas", ""]
        p += [f"- {escapar(x)}" for x in e.pegadinhas]
        p += [f"- ⚠ {escapar(x)}" for x in e.pegadinhas_suspeitas]
        p.append("")

    if e.teste:
        # Fechada porque pergunta com a resposta à vista não é recall, é leitura.
        p += ["## Teste-se", ""]
        for t in e.teste:
            p += caixa_dobravel("question", escapar(t["pergunta"]), escapar(t["resposta"]))

    return p


def _secoes_do_projeto(plano: Plano | None) -> list[str]:
    """O plano antes do conteúdo, com as tarefas em checkbox para eu ir marcando."""
    if plano is None:
        return []
    p: list[str] = []
    if plano.objetivo:
        p += ["## Objetivo", "", escapar(plano.objetivo), ""]

    def lista(titulo: str, itens: list[str], marca: str = "-") -> None:
        if itens:
            p.extend([f"## {titulo}", "", *[f"{marca} {escapar(i)}" for i in itens], ""])

    lista("Requisitos", plano.requisitos)
    lista("Ferramentas", plano.ferramentas)
    if plano.etapas:
        p += ["## Passo a passo", ""]
        for n, e in enumerate(plano.etapas, start=1):
            p += [f"### {n}. {escapar(e['etapa'])}", ""]
            p += [f"- [ ] {escapar(t)}" for t in e["tarefas"]]
            p.append("")
    lista("Prazos e valores", plano.prazos)
    lista("Cuidados", plano.cuidados)
    lista("A confirmar", plano.duvidas, "- [ ]")
    return p


_LINHA_CARIMBO = re.compile(r"^`⏱ \d+:\d\d`[ \t]*\n*", re.MULTILINE)


def sem_carimbos(texto: str) -> str:
    """Tira os `⏱ 08:20`. Eles servem por dentro, para ordenar o mapa da aula; na
    nota, o Pablo pediu para não aparecerem (17/12/2026)."""
    return _LINHA_CARIMBO.sub("", texto)


def montar_markdown(nota: Nota, *, fonte: str, duracao_min: float | None = None) -> str:
    """A nota inteira: frontmatter + resumo + conceitos + corpo + o que revisar.

    O frontmatter é lido pelo indexador (`fontes._frontmatter`), então tudo que
    está aqui vira metadado de busca sem código novo.
    """
    f = nota.fichamento
    fm = [
        "---",
        f'titulo: "{f.titulo}"',
        f"tags: [{', '.join(f.tags)}]",
        f"data: {date.today().isoformat()}",
        f'fonte: "{fonte}"',
        f"tipo: {'projeto' if nota.formato == 'projeto' else 'transcricao'}",
    ]
    if duracao_min:
        fm.append(f"duracao_min: {duracao_min:.0f}")
    if f.conceitos:
        # Vírgula dentro do conceito ("AND, OR e NOT") partiria o item em dois.
        itens = [
            '"' + c.replace('"', "'") + '"' if re.search(r"[,:#\[\]{}\"]", c) else c
            for c in f.conceitos
        ]
        fm.append(f"conceitos: [{', '.join(itens)}]")
    fm.append("---")

    partes = ["\n".join(fm), "", f"# {f.titulo}", ""]

    if f.resumo:
        partes += ["> [!resumo] Do que se trata", f"> {f.resumo}", ""]

    if f.destaques or f.suspeitos:
        partes += ["## Para lembrar", ""]
        partes += [f"- **{d}**" if d.endswith((".", "!", "?")) else f"- **{d}.**"
                   for d in map(escapar, f.destaques)]
        # Marcados, não escondidos: o modelo pode estar certo e o corpo
        # incompleto. O `⚠` é o que me faz conferir só estes, em vez de reler
        # os cinco — ou, pior, confiar nos cinco.
        partes += [
            f"- ⚠ **{d}**" if d.endswith((".", "!", "?")) else f"- ⚠ **{d}.**"
            for d in map(escapar, f.suspeitos)
        ]
        if f.suspeitos:
            partes += [
                "",
                "> [!atenção] Confira os marcados com ⚠",
                "> Citam um número ou fórmula que não aparece na transcrição. "
                "Pode ser erro do modelo, ou pode ser a aula tendo dito e o "
                "Whisper não ter ouvido.",
            ]
        partes.append("")

    if f.perguntas:
        partes += ["## O que esta nota responde", ""]
        partes += [f"- {escapar(p)}" for p in f.perguntas]
        partes.append("")

    if f.conceitos:
        partes += [
            "## Conceitos",
            "",
            " · ".join(f"**{c}**" for c in f.conceitos),
            "",
        ]

    partes += _secoes_de_estudo(nota.estudo)
    partes += _secoes_do_projeto(nota.plano)

    partes += ["## Conteúdo", "", sem_carimbos(nota.corpo).strip(), ""]

    # Os wikilinks entram no corpo, não no frontmatter: é assim que o Obsidian
    # monta o grafo e mostra "mencionada em" na nota do outro lado.
    if f.relacionadas:
        partes += ["## Relacionado", ""]
        partes += [f"- {link}" for link in f.relacionadas]
        partes.append("")

    if nota.corrigidos or nota.ruido:
        partes += ["---", "", "## Revisão da transcrição", ""]

    if nota.corrigidos:
        partes += [
            "Termos que o Whisper errou e o glossário corrigiu — confira se algum "
            "ficou errado e ajuste `data/glossario.json`:",
            "",
        ]
        partes += [f"- `{c}`" for c in nota.corrigidos]
        partes.append("")

    if nota.ruido:
        # Filtro que apaga em silêncio é filtro em que não dá para confiar: um
        # dia ele vai comer uma explicação que começava com "no próximo vídeo".
        partes += caixa_dobravel(
            "quote",
            f"{len(nota.ruido)} frase(s) descartadas como ruído de vídeo "
            "(inscrição, saudação, despedida)",
            "\n".join(f"- {escapar(r)}" for r in nota.ruido),
        )

    return "\n".join(partes)


def salvar(
    nota: Nota,
    *,
    raiz: Path,
    fonte: str,
    duracao_min: float | None = None,
    nome: str | None = None,
) -> Path:
    """Escreve na pasta escolhida, sem nunca sobrescrever nota existente."""
    pasta = raiz / (nota.fichamento.pasta or "Inbox")
    pasta.mkdir(parents=True, exist_ok=True)

    destino = pasta / (nome or nome_de_arquivo(nota.fichamento.titulo))
    n = 2
    while destino.exists():
        # Sobrescrever nota antiga é a única perda irreversível deste caminho.
        destino = pasta / f"{destino.stem.rstrip('-0123456789') or 'nota'}-{n}.md"
        n += 1

    destino.write_text(
        montar_markdown(nota, fonte=fonte, duracao_min=duracao_min), encoding="utf-8"
    )
    nota.caminho = destino
    logger.info(f"Nota salva: {destino}")
    _anotar_no_indice(pasta, destino, nota.fichamento)
    return destino


# O vault já tem 7 arquivos `_Índice <assunto>.md` — é a porta de entrada de cada
# matéria, escrita à mão. Uma nota que não entra ali existe mas não é encontrada
# por quem navega, só por quem busca.
_SECAO_TRANSCRICOES = "## Transcrições"


def _anotar_no_indice(pasta: Path, nota: Path, ficha: Fichamento) -> None:
    """Acrescenta a nota ao `_Índice ....md` da pasta, se houver um.

    **Só acrescenta, nunca reescreve.** O índice é um arquivo que o Pablo
    escreveu à mão, com ordem e comentários pensados; um programa que o
    reorganiza destrói trabalho. A linha entra numa seção própria, no fim, e é
    trivial de remover.
    """
    indices = sorted(pasta.glob("_Índice*.md")) or sorted(pasta.glob("_indice*.md"))
    if not indices:
        return

    alvo = indices[0]
    linha = f"- [[{nota.stem}]]" + (f" — {ficha.resumo.split('.')[0]}." if ficha.resumo else "")
    try:
        texto = alvo.read_text(encoding="utf-8")
        if f"[[{nota.stem}]]" in texto:
            return
        if _SECAO_TRANSCRICOES in texto:
            texto = texto.replace(_SECAO_TRANSCRICOES, f"{_SECAO_TRANSCRICOES}\n\n{linha}", 1)
        else:
            texto = f"{texto.rstrip()}\n\n{_SECAO_TRANSCRICOES}\n\n{linha}\n"
        alvo.write_text(texto, encoding="utf-8")
        logger.info(f"Nota anotada em {alvo.name}")
    except OSError as e:
        logger.warning(f"Não consegui anotar em {alvo.name}: {e}")


# ── Taxonomia do vault (o que já existe) ──────────────────────────


# Pastas que guardam arquivo, não assunto: oferecê-las como destino de uma nota
# de estudo só cria chance de erro.
_PASTAS_NAO_TEMATICAS = {"img", "imgs", "images", "anexos", "pdf", "pdfs", "assets"}


def pastas_do_vault(raiz: Path) -> list[str]:
    """As pastas que já existem, relativas à raiz — o cardápio do fichamento.

    **Sem limite de profundidade.** Com 2 níveis o modelo não via
    `Machine Learning/08 - LLMs e IA Generativa`; com 3, depois de eu arrumar o
    curso em `Pessoal/SQL Database Specialist/<módulo>/<aula>`, sumiram todas as
    pastas de aula: a tela não as oferecia, e a que o modelo sugeriu certo —
    `.../Fundamentos de Banco de Dados/Modelagem de Dados para Banco de Dados` —
    foi recusada como "não existe". Qualquer corte fixo quebra no próximo nível
    que eu criar, e o vault inteiro tem 70 pastas: cabe no prompt.
    """
    if not raiz.is_dir():
        return []
    saida = set()
    for caminho in raiz.rglob("*"):
        if not caminho.is_dir() or any(p.startswith((".", "_")) for p in caminho.parts):
            continue
        if caminho.name.lower() in _PASTAS_NAO_TEMATICAS:
            continue
        saida.add(str(caminho.relative_to(raiz)))
    return sorted(saida)


@dataclass(slots=True)
class Vizinho:
    """Uma nota que já existe e fala do mesmo assunto.

    `trecho` é o pedaço que a busca casou: vai ao prompt para o modelo ter o
    enunciado certo à mão, em vez de deduzi-lo da transcrição.
    """

    titulo: str
    caminho: Path
    pasta: str
    distancia: float | None = None
    trecho: str = ""

    @property
    def wikilink(self) -> str:
        return f"[[{self.caminho.stem}]]"


async def vizinhos(
    texto: str, raiz: Path, *, n: int = 5, excluir: Path | None = None
) -> list[Vizinho]:
    """As notas do vault mais parecidas com esta transcrição.

    shortcut: o índice semântico saiu do Copiloto, então não há vizinho: a
    pasta é a que o modelo escolheu e a nota sai sem "Relacionado". Para voltar,
    ligar uma busca aqui de novo.
    """
    return []


_TAG_NA_NOTA = re.compile(r"(?:^tags:\s*\[([^\]]*)\])|(?:(?:^|\s)#([a-zA-Z][\w/-]{1,30}))", re.M)


def tags_do_vault(raiz: Path, *, limite_arquivos: int = 400) -> list[str]:
    """As tags já em uso — para o modelo reaproveitar em vez de criar sinônimo."""
    contagem: dict[str, int] = {}
    for i, arquivo in enumerate(raiz.rglob("*.md")):
        if i >= limite_arquivos:
            break
        try:
            texto = arquivo.read_text(encoding="utf-8")[:2000]
        except (OSError, UnicodeDecodeError):
            continue
        for lista, solta in _TAG_NA_NOTA.findall(texto):
            for t in (lista.split(",") if lista else [solta]):
                t = t.strip().strip("\"'").lower()
                if t:
                    contagem[t] = contagem.get(t, 0) + 1
    return [t for t, _ in sorted(contagem.items(), key=lambda kv: -kv[1])]


# ── O caminho inteiro ─────────────────────────────────────────────


async def catalogar(
    corpo: str,
    *,
    tema: str,
    raiz_vault: Path,
    texto_da_busca: str | None = None,
    corrigidos: list[str] | None = None,
    ruido: list[str] | None = None,
    excluir: Path | None = None,
) -> Nota:
    """Corpo já reescrito → `Nota` catalogada: vizinhos, pasta, título, tags.

    A segunda metade de `processar`, separada porque a gravação ao vivo chega
    aqui com o corpo **pronto**: os blocos foram reescritos durante a aula, e o
    que sobrou para depois do `parar` é só isto.

    `texto_da_busca` é o texto limpo, e não o reescrito, porque é dele que sai a
    vizinhança — e o reescrito ainda pode estar sem um bloco quando o LLM caiu no
    meio. Sem ele, a busca usa o próprio corpo.
    """
    proximos = await vizinhos(texto_da_busca or corpo, raiz_vault, excluir=excluir)
    if proximos:
        logger.info(
            "Vizinhos: " + ", ".join(f"{v.titulo!r} ({v.pasta})" for v in proximos[:3])
        )

    ficha = await fichar(
        corpo,
        tema=tema,
        pastas=pastas_do_vault(raiz_vault),
        tags_do_vault=tags_do_vault(raiz_vault),
        proximos=proximos,
    )
    # Depois do fichamento, e não em paralelo: as duas chamadas disputariam o
    # mesmo provider, e é o fichamento que decide se a nota tem onde morar.
    return Nota(
        fichamento=ficha,
        corpo=corpo,
        corrigidos=corrigidos or [],
        ruido=ruido or [],
        estudo=await estudar(corpo, tema=ficha.titulo or tema),
    )


async def processar(
    bruto: str,
    *,
    tema: str,
    raiz_vault: Path,
    glossario: dict[str, str] | None = None,
    reescrever_com_llm: bool = True,
    marcas: list[tuple[int, str]] | None = None,
    excluir: Path | None = None,
) -> Nota:
    """Transcrição crua → `Nota` pronta para salvar. Não escreve em disco."""
    g = glossario or carregar_glossario()
    texto, corrigidos, ruido = limpar(bruto, g)

    if marcas:
        # Glossário e filtro de ruído valem para os pedaços também: são eles que
        # viram os blocos quando a nota vem de gravação.
        marcas = [(seg, limpar(t, g)[0]) for seg, t in marcas]
        marcas = [(seg, t) for seg, t in marcas if t.strip()]
    corpo = (
        await reescrever(texto, tema=tema, marcas=marcas) if reescrever_com_llm else texto
    )

    # A vizinhança vem do texto **já corrigido pelo glossário**: buscar por
    # "pigvector" no índice não acha as notas sobre pgvector.
    return await catalogar(
        corpo,
        tema=tema,
        raiz_vault=raiz_vault,
        texto_da_busca=texto,
        corrigidos=corrigidos,
        ruido=ruido,
        excluir=excluir,
    )
