DESCRICAO: O relatório de vendas caiu de 1,8 s para 0,2 s com um índice e uma consulta reescrita.
---
O relatório de vendas abria em 1,8 s. Parece pouco, até você ver a gerente da loja clicar três vezes seguidas achando que o sistema travou. Troquei uma consulta, criei um índice, e ele passou a abrir em 0,2 s.

## Onde o tempo estava indo

A consulta somava os pedidos do mês filtrando por loja e por data. O plano do Postgres mostrou a causa: ele lia a tabela inteira, com 200 mil linhas, para devolver 30 linhas.

```sql
EXPLAIN ANALYZE
SELECT dia, SUM(total)
FROM pedidos
WHERE loja_id = 7 AND dia >= '2026-01-01'
GROUP BY dia;
```

Eu teria perdido a tarde mexendo no Python, que gastava só 40 ms.

## O que mudou

Um índice com as duas colunas do filtro, na ordem em que a consulta usa:

```sql
CREATE INDEX ix_pedidos_loja_dia ON pedidos (loja_id, dia);
```

A ordem importa. Com `dia` na frente, o banco ainda passaria por todas as lojas. A [documentação do Postgres](https://www.postgresql.org/docs/current/indexes-multicolumn.html) explica o caso com mais detalhe.

## O resultado

De 1,8 s para 0,2 s, medido dez vezes seguidas, no mesmo computador. O índice ocupa 6 MB e deixou a gravação de um pedido 1 ms mais lenta. Achei barato.

Tem um relatório que demora no seu sistema? [Me conta qual é](/contato).
