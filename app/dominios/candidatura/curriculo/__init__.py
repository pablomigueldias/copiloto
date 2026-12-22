"""Currículo adaptado a uma vaga — selecionando e reformulando, nunca inventando.

O gerador **não escreve um currículo**. Ele escolhe, entre os fatos do Perfil
Mestre, quais entram e em que ordem, e reescreve cada bullet com a linguagem da
vaga. O documento é montado por código a partir dessa seleção.

Sendo JSON com o item de origem nomeado, e não texto corrido, o pior caso é um
bullet ruim — nunca uma empresa ou seção inventada.

**A verificação final é a que vale.** Três camadas:

1. o prompt recebe só o perfil e a vaga;
2. a saída referencia projetos e experiências pelo nome exato do perfil;
3. **toda tecnologia citada é conferida contra a lista branca** — o que não
   estiver no perfil é removido, e o que foi removido vira medida.

O modelo acrescenta "Kubernetes" porque combina com o resto do texto. Em
entrevista técnica isso é reprovação.

## As regras do texto

- **competências agrupadas** por categoria (`ats.TAXONOMIA`): o modelo escolhe
  QUAIS habilidades entram, o código decide ONDE cada uma mora;
- **espelhar o termo exato da vaga** quando o perfil sustenta: se a vaga diz
  "React.js", escrever "React.js" e não "React" — o ATS ranqueia por casamento
  de string, não por sinônimo;
- **bullets de realização** por experiência, com verbo no início.

## O que o parser de ATS exige

Parser de ATS (Workday, Greenhouse, Lever, Ashby, iCIMS) quebra em duas colunas,
tabela, caixa de texto, cabeçalho/rodapé de página, ícone no lugar de rótulo e
PDF de imagem. Além disso:

- **entrada de experiência sem data é motivo de recusa automática** em vários
  sistemas — daí `avisos` apontar experiência sem mês, e `ats.periodo()`
  normalizar toda data para um formato só;
- **repetição artificial de palavra-chave é punida** (texto branco, seção
  "Palavras-chave"): o gerador é proibido de criar seção assim, e a sigla é
  escrita por extenso UMA vez, não em todo bullet;
- **o título tem que espelhar o do anúncio**, letra por letra: "Desenvolvedor
  de IA" e "Engenheiro de IA" são strings diferentes para o filtro. Por isso o
  título não é o modelo que escreve.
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
