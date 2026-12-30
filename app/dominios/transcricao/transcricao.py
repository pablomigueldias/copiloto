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

## Onde está cada etapa

`limpeza` (1 a 3), `reescrita` (4), `fichamento` (5) e `camada_estudo` (6). O que o
modelo devolve passa por `conferencia`; `taxonomia` lê o vault e `nota_md` escreve
nele. Aqui fica só a ordem.

Transcrição de projeto troca as etapas 5 e 6 pelo plano de execução: ver `projeto`.
"""
from __future__ import annotations

from pathlib import Path

from app.core.logger import get_logger
from app.dominios.transcricao.camada_estudo import estudar
from app.dominios.transcricao.fichamento import fichar
from app.dominios.transcricao.limpeza import carregar_glossario, limpar
from app.dominios.transcricao.nota_md import Nota
from app.dominios.transcricao.reescrita import reescrever
from app.dominios.transcricao.taxonomia import pastas_do_vault, tags_do_vault, vizinhos

logger = get_logger()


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
