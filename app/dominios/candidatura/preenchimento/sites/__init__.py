"""O que é de um site só. Cada um tem o seu arquivo, e o leitor geral não muda por causa dele.

Um site aqui define: `A_CLICAR` e `CAMPOS` (JavaScript), `anexar`, `arrumar`, `opcoes`,
`escolher`, `escrever_data` e `resposta`.
"""
from __future__ import annotations

from app.dominios.candidatura.preenchimento.sites import inhire, successfactors

SITES = {"successfactors.eu": successfactors, "successfactors.com": successfactors}
# Seletor da aba seguinte do mesmo formulário, clicável quando a atual está completa.
PROXIMA_ABA = {"inhire.app": inhire.PROXIMA_ABA}


def do_site(site: str):
    return SITES.get(site)
