"""O que já existe no vault: pastas, tags e notas vizinhas."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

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
