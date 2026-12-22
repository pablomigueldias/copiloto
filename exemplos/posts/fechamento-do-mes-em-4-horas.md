Todo dia 1º, alguém abria 40 planilhas, uma por loja, e copiava os totais para uma quadragésima primeira. Levava 3 dias. Hoje um script faz a cópia, e a pessoa só olha as lojas que não bateram.

## O problema não era a conta

Somar é fácil. O que consumia os 3 dias era descobrir que a loja 12 tinha renomeado a coluna `Total` para `Total R$`, e que a loja 31 tinha mandado o mês errado.

Por isso o script começa conferindo, e só depois soma.

## Como ficou

```python
import pandas as pd

ESPERADAS = {"dia", "forma_pagamento", "total"}

def ler(caminho):
    tabela = pd.read_excel(caminho).rename(columns=str.lower)
    faltando = ESPERADAS - set(tabela.columns)
    if faltando:
        raise ValueError(f"{caminho.name}: faltam {sorted(faltando)}")
    return tabela
```

A loja com problema aparece pelo nome, com o motivo. As outras seguem. O [`read_excel` do pandas](https://pandas.pydata.org/docs/reference/api/pandas.read_excel.html) dá conta do resto.

## O que mudou no mês

O fechamento foi de 3 dias para 4 horas. Dessas, 3 h são de gente conferindo as lojas que não bateram, e é ali que o tempo dela vale mais.

Na primeira rodada, 6 das 40 lojas vieram com erro. No mês seguinte foram 2, porque agora o aviso chega no mesmo dia.

Tem um fechamento que trava a sua equipe? [Me conta como ele é hoje](/contato).
