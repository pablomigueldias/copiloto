---
tags: [postgresql, sql]
pilar: dados-ml
blog: ideia
---
# Índice composto no relatório de vendas

O relatório abria em 1,8 s. A tabela de pedidos tem 200 mil linhas e a consulta devolve 30.

- `EXPLAIN ANALYZE` mostrou leitura da tabela inteira.
- Índice em `(loja_id, dia)`: caiu para 0,2 s, medido dez vezes.
- Custo: 6 MB de disco e 1 ms a mais por gravação.
- O Python gastava só 40 ms: não era ele.
