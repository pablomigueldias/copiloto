# 0003. Claude pelo CLI, sem chave de API

**Situação:** aceita (17/12/2026)

## Contexto

O sistema tem um usuário só, que já assina o Claude. Uma chave de API seria uma
segunda conta, cobrada por token, e mais um segredo para guardar.

## Decisão

O provider executa `claude -p` com o login que já existe na máquina
(`app/core/llm/providers/claude_cli.py`). As variáveis de chave são retiradas do
ambiente, para a cobrança nunca cair por token sem querer.

O texto que entra é de terceiros (vaga, vídeo, página) e pode conter frases que
parecem ordens. Por isso a chamada vai sem ferramentas, sem MCP e sem as
configurações do usuário. Só duas exceções, pedidas por quem chama: a busca na web
e a leitura de um único arquivo, copiado para uma pasta vazia.

O modelo varia com o peso da tarefa: Haiku no leve, Sonnet no geral, Opus nos
agentes de `CLAUDE_DETALHADO`.

## Consequências

- Não há chave para vazar nem conta por token, mas há o limite da assinatura.
- Os agentes de `LIVRE_AGENTES` podem tentar antes um modelo gratuito, com o
  Claude de reserva.
- O CLI não aceita temperatura: a da rota é ignorada.
- Serve para uma pessoa na própria máquina. Atender outros usuários exigiria a API.
- Quem clona sem login usa o provider de respostas prontas (`copiloto.sh demo`).
