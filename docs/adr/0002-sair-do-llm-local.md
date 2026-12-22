# 0002. O texto sai do LLM local

**Situação:** aceita (17/12/2026)

## Contexto

O projeto nasceu com modelos locais pelo Ollama, numa placa de 6 GB, dividida com
o Whisper. A máquina não dava conta, e a qualidade também não: numa aula de
lógica, o `llama3.1:8b` escreveu uma Lei de Morgan falsa ("a negação de P ou Q é
P e Q"). Numa nota de estudo, isso é pior do que não ter nota.

## Decisão

Quem escreve é o Claude ([0003](0003-claude-pelo-cli-sem-chave.md)). O Whisper
continua local, agora com a placa só para ele. O Gemini, que cobria parte das
tarefas, saiu junto. A busca nas notas por embedding saiu em 22/12/2026, e com
ela o último uso do Ollama.

## Consequências

- **O texto que o modelo lê sai da máquina.** O áudio não sai.
- O que não pode sair precisa de bloqueio explícito
  ([0006](0006-comercial-bloqueado-para-o-llm.md)).
- Sem internet, a gravação e a transcrição funcionam; a escrita, não.
