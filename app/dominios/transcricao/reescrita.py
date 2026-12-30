"""Cada bloco da transcrição reescrito pelo LLM, e a montagem deles no corpo da nota."""
from __future__ import annotations

import re

from app.core.llm import gateway
from app.core.llm.tipos import LLMErro
from app.core.logger import get_logger
from app.dominios.transcricao.limpeza import PALAVRAS_POR_BLOCO, blocos

logger = get_logger()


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
    return _aninhar_titulos(consertar_caixas(texto))


# `> [!exemplo] Título` — com ou sem o `>` que o modelo esquece.
_ABRE_CAIXA = re.compile(r"^\s*(?:>\s*)?\[!([^\]\s]+)\]")


def consertar_caixas(texto: str) -> str:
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
