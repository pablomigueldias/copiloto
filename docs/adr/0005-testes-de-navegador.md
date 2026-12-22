# 0005. Testes de navegador para o que só aparece na tela

**Situação:** aceita (16/08/2026)

## Contexto

A suíte tinha 375 testes verdes enquanto o painel apagava, a cada 15 segundos, o
texto que estava sendo digitado. Outro defeito escondia o botão "colar vaga" de
quem tinha a aba aberta desde antes da atualização. Nenhum teste que não abre um
navegador pegaria os dois.

## Decisão

`tests/ui/` usa Playwright contra o sistema de verdade: API com banco de teste e
front apontado para ela. Entram ali os comportamentos que dependem do navegador;
regra de negócio continua nos testes comuns, que são mais rápidos.

Eles ficam fora do `pytest` padrão, porque exigem o Chromium. Rodam com
`pytest -m ui` e, no CI, a cada PR.

## Consequências

- Defeitos de foco, atualização automática e rascunho perdido têm onde ser testados.
- São mais lentos e às vezes falham por tempo de espera, não por defeito.
