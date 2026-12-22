# 0006. Os agentes comerciais não usam LLM externo

**Situação:** aceita (dezembro de 2026)

## Contexto

O módulo comercial guarda dados de leads e clientes, que são de terceiros. Com o
modelo local, eles não saíam da máquina. Desde a decisão
[0002](0002-sair-do-llm-local.md), qualquer chamada de LLM sai.

## Decisão

O gateway recusa os agentes cujo nome começa por um prefixo de `CLAUDE_BLOQUEADO`
(padrão: `comercial,redator_comercial`), antes de escolher o provider. A recusa
vale também para os modelos gratuitos. O bloqueio está no valor padrão do código,
para um `.env` incompleto não abrir a porta.

## Consequências

- O que depende de modelo no comercial (ficha, redação, funil do bot) fica parado.
  O cadastro e o acompanhamento de leads funcionam.
- O módulo é experimental até existir uma saída que não exponha os dados, como um
  modelo local que dê conta.
- O bloqueio é pelo nome: um agente novo que leia dados de leads precisa usar um
  dos prefixos, ou passa.
