"""O que é de um site só. Cada um tem o seu arquivo, e o leitor geral não muda por causa dele.

O módulo de um site define só o que nele é diferente; o que faltar segue o geral:

- `resposta(rotulo, secao, fatos, respostas)`: que dado o campo pede, no jeito de falar do site.
- `CAMPOS` (JavaScript): os campos que o leitor geral não vê. `arrumar(campos, fatos)`: acerta o lido.
- `ANTES_DE_LER` (JavaScript): marca na página o que o leitor geral precisa reconhecer.
- `A_CLICAR` (JavaScript): o que abrir antes de ler. `PROXIMA_ABA`: seletor da aba seguinte.
- `LISTAS`: os tipos de campo cuja lista é dele, com `opcoes` e `escolher`.
- `anexar` e `escrever_data`: para componentes próprios. O anexo comum, com campo ou botão, é o de `anexos.py`.
- `CARTAO`: seletor do item que já está salvo e se edita ali mesmo, sem "Salvar".
- `certificar`: abre um painel e escolhe um certificado na lista fechada do site; sem o nome, "Outro".
- `NAO_ADICIONAR`: as partes ("curso"…) cujo botão de adicionar quer dizer outra coisa.
- `CURRICULO_PRIMEIRO`: o site recria a página, ou a preenche, depois de receber o currículo.

Site novo: crie o arquivo, registre em `SITES` e imite a página dele num teste.
"""
from __future__ import annotations

from app.dominios.candidatura.preenchimento.sites import (
    btg,
    csod,
    inhire,
    jobbol,
    successfactors,
    workday,
)

SITES = {
    "btgpactual.com": btg,
    "csod.com": csod,
    "inhire.app": inhire,
    "jobbol.com.br": jobbol,
    "myworkdayjobs.com": workday,
    "successfactors.com": successfactors,
    "successfactors.eu": successfactors,
}


def do_site(site: str, parte: str, padrao=None):
    """O que este site define com o nome `parte`, ou `padrao` se ele segue o geral."""
    return getattr(SITES.get(site), parte, padrao)
