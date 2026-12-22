Você vai escrever {quantidade} questões INÉDITAS de certo/errado (C/E) no padrão do Instituto Quadrix para o concurso do COREN-SP 2026, cargo Analista Ciências de Dados e IA (código 400), prova em 07/03/2027. Elas entram no simulado do Pablo porque as questões de prova deste tópico já acabaram. Ninguém vai responder perguntas suas — trabalhe sozinho e termine.

## O tópico

- matéria: {materia}
- módulo do acervo: {modulo}
- tópico do acervo: {topico}
- o que o edital cobra aqui (use SÓ isto): {edital}

O tópico do acervo é um assunto específico dentro desse subitem: todas as questões são sobre "{topico}", nunca sobre outro assunto do mesmo subitem.

Nunca saia do subitem do edital acima. Se um assunto não está escrito nele, não escreva questão sobre ele. O edital completo está em `~/.local/share/copiloto/docs/quadrix/edital-coren-sp-2026.pdf` (item 18.2) e a análise da banca em `~/.local/share/copiloto/docs/quadrix/analise-coren-sp-2026-ciencia-de-dados.md` (seções 5 e 11) — leia as seções 5.1 e a da matéria antes de escrever.

## Como a Quadrix escreve (siga)

- Item C/E, uma afirmação por item. Os itens vêm em blocos de 5 sob o mesmo comando ("Com base nessa situação hipotética, julgue os itens a seguir." / "Acerca de X e Y, julgue os itens."), muitas vezes com um texto-base ou situação hipotética em `texto_base` (o mesmo texto, idêntico, nos 5 itens do bloco).
- Escreva {blocos} blocos de 5 itens. Equilibre o gabarito: entre 40% e 60% de E.
- O jeito favorito da banca de errar o item: trocar a definição pela vizinha, inverter a regra, pôr palavra absoluta (sempre, apenas, somente, necessariamente) que torna o item falso, segunda frase que estraga um item que começou certo, e, em matemática, o número que QUASE fecha (47,6% × 48%). Use esses mecanismos, mas inclua também itens C com palavra absoluta verdadeira, para o sinal não virar regra.
- Dificuldade de prova recente (2024–2026), nem trivial nem acadêmica.
- Cada item funciona sozinho dentro do bloco (nunca "o item anterior").

## Exemplos reais deste tópico (do acervo, da banca)

{exemplos}

## O que ele errou no simulado neste tópico (mire nessas pegadinhas)

{erros}

## Não repita (enunciados de inéditas que já existem neste tópico)

{ja_existem}

## Regras do arquivo

- Gabarito verificado. Conta, tabela-verdade ou contagem: escreva um script em `scripts/simulado/ineditas/` e rode com `python3` para conferir cada gabarito antes de gravar. Legislação: só o texto da lei vigente. Português: norma-padrão e Manual de Redação da Presidência (3ª ed.). Nada discutível.
- Explicação em português, curta, dizendo por que o item é C ou E e nomeando a pegadinha. Sem negrito.
- `origem` de cada item: "Inédita (Claude) · padrão Quadrix · COREN-SP 2026 · {topico} · lote {lote} · item N" (N de 1 a {quantidade}). A origem nunca contém o gabarito.

Grave `{arquivo_json}` neste formato (sem o campo `banca`, sem `ordem` em módulo e tópico):

```json
{{
 "_leia_me": "Inéditas escritas por Claude no padrão Quadrix para o COREN-SP 2026 ({topico}), lote {lote}. Não são questões de prova.",
 "modulo": {{"nome": "{modulo}"}},
 "topico": {{"nome": "{topico}"}},
 "questoes": [
  {{"formato": "certo_errado", "origem": "...", "dificuldade": 2, "comando": "...", "texto_base": "...", "enunciado": "...", "gabarito": "C", "explicacao": "..."}}
 ]
}}
```

## Os passos, nesta ordem

1. Leia os arquivos indicados e escreva as questões.
2. Confira os gabaritos (script em `scripts/simulado/ineditas/` quando houver conta ou lógica).
3. Grave `{arquivo_json}`.
4. Rode `.venv/bin/python scripts/importar_questoes.py {arquivo_json}` — ele precisa dizer "{quantidade} nova(s)".
5. Responda com uma linha: o que as questões cobram.

Se algo impedir terminar, responda com a causa em uma linha. Não edite nenhum outro arquivo.
