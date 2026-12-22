# 0004. O front é um app Next.js

**Situação:** aceita (22/08/2026)

## Contexto

O painel era HTML, CSS e JavaScript puros, servidos pelo FastAPI. Valia enquanto
eram três telas. O design seguinte tinha oito, com gaveta, diálogo, tabela com
busca e estados de revisão: mantê-lo à mão seria escrever um framework de
componentes sem chamá-lo assim. Sem build, o navegador também servia do cache
módulos antigos contra um backend novo.

## Decisão

O front é um app Next.js com TypeScript, em `web/`. O navegador fala só com ele, e
o Next repassa `/api/*` ao FastAPI. Com a mesma origem, o cookie de sessão
`httpOnly` funciona sem CORS e sem certificado local.

## Consequências

- São dois processos para subir; `scripts/copiloto.sh up` cuida disso.
- O repositório ganhou Node, `node_modules` e um passo de build.
- O estado da gravação mora na memória da API: o front precisa apontar para o
  mesmo processo que está gravando, e só pode haver um.
