"""O currículo como dado: o que o LLM escolheu e o que a verificação derrubou."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass(slots=True)
class Curriculo:
    titulo: str
    resumo: str = ""
    competencias: list[dict] = field(default_factory=list)   # [{categoria, itens}]
    experiencias: list[dict] = field(default_factory=list)
    projetos: list[dict] = field(default_factory=list)
    formacao: list[dict] = field(default_factory=list)
    certificacoes: list[dict] = field(default_factory=list)
    # O que a verificação derrubou. Não é detalhe de log: é a medida de quanto
    # o modelo tentou inventar, e o que decide se o prompt precisa mudar.
    rejeitados: list[str] = field(default_factory=list)
    # Problemas de ATS que só o Pablo resolve (data faltando, projeto sem número).
    avisos: list[str] = field(default_factory=list)

    @property
    def competencias_planas(self) -> list[str]:
        return [i for g in self.competencias for i in g.get("itens", [])]

    def como_json(self) -> dict:
        return asdict(self)
