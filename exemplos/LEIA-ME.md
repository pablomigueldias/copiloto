# Dados do modo demo

Tudo aqui é inventado: a pessoa, as empresas, as vagas, as mensagens e as notas.
`scripts/seed_demo.py` carrega estes arquivos no banco `copiloto_demo`.

Para um teste conseguir conferir isso, dado de contato segue uma marca:

- e-mail só `@exemplo.com.br`
- telefone só `(11) 90000-00xx`
- site inventado só em domínio `.test`

`llm/` tem as respostas prontas que entram no lugar do Claude: um arquivo por
agente, `agente@marca` quando a resposta só serve para uma vaga ou um post.
