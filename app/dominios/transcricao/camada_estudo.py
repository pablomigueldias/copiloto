"""Mapa, definições, pegadinhas e perguntas: o que se lê ao reabrir a nota."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.core.llm import gateway
from app.core.llm.tipos import LLMErro
from app.core.logger import get_logger
from app.dominios.transcricao.conferencia import ancorar, latex_para_simbolo

logger = get_logger()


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
