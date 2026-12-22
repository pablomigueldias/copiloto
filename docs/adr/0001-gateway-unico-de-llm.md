# 0001. Todo LLM passa por um gateway único

**Situação:** aceita (agosto de 2026)

## Contexto

No projeto anterior havia quatro caminhos diferentes para chamar um modelo, e só
um gravava o que acontecia. Justamente os que mais erravam ficavam sem registro.

## Decisão

Nenhum agente fala com um modelo diretamente: todos chamam `gerar()`, em
`app/core/llm/gateway.py`. É ele que escolhe o modelo pela tarefa e pelo agente,
valida o JSON e pede de novo quando vem inválido, abre o circuito de um serviço
caído e grava uma linha por chamada, com sucesso ou falha.

O código decide o fluxo; o modelo só faz tarefas pontuais dentro dele.

## Consequências

- Trocar de provider é mexer em configuração e num arquivo em `providers/`, sem
  tocar nos agentes. Foi o que tornou barata a decisão [0002](0002-sair-do-llm-local.md).
- Bloqueios de privacidade têm um lugar só ([0006](0006-comercial-bloqueado-para-o-llm.md)).
- O gateway é ponto único de falha: um erro nele atinge todos os agentes.
