"""Currículo adaptado a uma vaga — selecionando e reformulando, nunca inventando.

O gerador **não escreve um currículo**. Ele escolhe, entre os fatos do Perfil
Mestre, quais entram e em que ordem, e reescreve cada bullet com a linguagem da
vaga. O documento é montado por código a partir dessa seleção.

A diferença não é sutil: se a saída fosse texto corrido, "inventar uma seção" ou
"acrescentar uma empresa" seria possível. Sendo JSON com o item de origem
nomeado, o pior caso vira um bullet ruim — nunca um fato falso.

**A verificação final é a que vale.** Três camadas:

1. o prompt recebe só o perfil e a vaga;
2. a saída referencia projetos e experiências pelo nome exato do perfil;
3. **toda tecnologia citada é conferida contra a lista branca** — o que não
   estiver no perfil é removido, e o que foi removido vira medida.

Um 4B vai querer acrescentar "Kubernetes" porque combina com o resto do texto.
Em entrevista técnica isso é reprovação, com a cara do Pablo na frente.

## O que veio do gerador do Prospector

Três acertos do repo antigo (`analyzers/curriculo/prompt_builder.py`), mantidos:

- **competências agrupadas** por categoria em vez de uma lista corrida de
  trinta itens — só que a categoria virou tabela (`ats.TAXONOMIA`): o modelo
  escolhe QUAIS habilidades entram, o código decide ONDE cada uma mora;
- **espelhar o termo exato da vaga** quando o perfil sustenta: se a vaga diz
  "React.js", escrever "React.js" e não "React" — o ATS ranqueia por casamento
  de string, não por sinônimo. Espelhar não é inventar;
- **bullets de realização** por experiência, com verbo no início.

## O que a pesquisa de 2026 acrescentou

Parser de ATS (Workday, Greenhouse, Lever, Ashby, iCIMS) ainda quebra em: duas
colunas, tabela, caixa de texto, cabeçalho/rodapé de página, ícone no lugar de
rótulo e PDF de imagem. E há uma novidade que não existia há três anos:

- **entrada de experiência sem data é motivo de recusa automática** em vários
  sistemas — daí `avisos` apontar experiência sem mês, e `ats.periodo()`
  normalizar toda data para um formato só;
- **repetição artificial de palavra-chave agora é punida** (texto branco, seção
  "Palavras-chave"), então o gerador é proibido de criar seção assim — e a
  sigla é escrita por extenso UMA vez, não em todo bullet;
- **o título tem que espelhar o do anúncio**, letra por letra: "Desenvolvedor
  de IA" e "Engenheiro de IA" são a mesma vaga para mim e strings diferentes
  para o filtro. Por isso o modelo não escreve mais o título.
"""
from app.dominios.candidatura.curriculo.certificacoes import certificacoes_da_vaga
from app.dominios.candidatura.curriculo.geracao import gerar, perfil_para_prompt
from app.dominios.candidatura.curriculo.modelo import Curriculo
from app.dominios.candidatura.curriculo.texto import como_texto, de_texto
from app.dominios.candidatura.curriculo.verificacao import verificar

__all__ = [
    "Curriculo",
    "certificacoes_da_vaga",
    "como_texto",
    "de_texto",
    "gerar",
    "perfil_para_prompt",
    "verificar",
]
