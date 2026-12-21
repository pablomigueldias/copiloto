"""O que eu já estudei, segundo o Second Brain.

Vale o **tema** (a pasta do curso e o nome da nota), não a menção: uma nota que
cita Azure de passagem não é estudo de Azure. E estudo não é experiência: cobre
"conhecimento em X", nunca "3 anos com X", e por isso fica fora da lista branca
que libera os bullets do currículo.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select

from app.config import settings
from app.db.models.conhecimento import ConhecimentoChunk
from app.db.session import get_session

# Pasta de organização não é matéria.
_NAO_E_TEMA = {"pessoal", "modulos", "módulos", "aulas", "notas", "anexos", "portugues", "português"}


@dataclass(slots=True)
class Estudos:
    temas: list[str] = field(default_factory=list)   # pastas, as mais cheias primeiro
    notas: list[str] = field(default_factory=list)

    def nota_sobre(self, termo: str) -> str | None:
        """O tema ou a nota que trata deste termo — a prova que aparece na tela."""
        from app.candidatura.perfil import normalizar

        n = normalizar(termo)
        if len(n) < 2:
            return None
        padrao = re.compile(rf"(?<![a-z0-9+#]){re.escape(n)}(?![a-z0-9+#])")
        return next((t for t in (*self.temas, *self.notas) if padrao.search(normalizar(t))), None)


def montar(caminhos: list[str], raiz: Path) -> Estudos:
    contagem: dict[str, int] = {}
    notas: list[str] = []
    for c in caminhos:
        try:
            partes = Path(c).relative_to(raiz).parts
        except ValueError:
            continue
        if any(p.startswith((".", "_")) for p in partes):
            continue  # `_inbox`, `_Sistema`: cópia ou modelo, não nota de estudo
        for pasta in partes[:-1]:
            if pasta.lower() not in _NAO_E_TEMA:
                contagem[pasta] = contagem.get(pasta, 0) + 1
        notas.append(Path(partes[-1]).stem.replace("-", " "))
    return Estudos(sorted(contagem, key=lambda t: (-contagem[t], t)), sorted(set(notas)))


async def carregar() -> Estudos:
    async with get_session() as s:
        caminhos = list(await s.scalars(
            select(ConhecimentoChunk.fonte_ref)
            .where(ConhecimentoChunk.fonte_tipo == "nota").distinct()
        ))
    return montar(caminhos, settings.vault_dir)
