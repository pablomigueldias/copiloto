"""O quadro da prova do COREN-SP 2026 (Quadrix), cargo 400 — Analista Ciências de Dados e IA.

O simulado do edital (`simulado_edital.py`) sai inteiro daqui:

- **matéria** — a quantidade de itens que ela tem na prova de verdade. O edital
  (nº 1, de 25/11/2026) fixa 40 básicos, 30 complementares e 50 específicos; a
  divisão dos 40 básicos em 20 de Português, 10 de RLM e 10 de Inglês é a que se
  repete em todas as provas de conselho da Quadrix de 2023 a 2026
  (`docs/quadrix/analise-coren-sp-2026-ciencia-de-dados.md`, seção 2).
- **tópico** — o tópico do acervo (o mesmo nome do módulo de estudo) e o peso
  dele dentro da matéria. O peso vem da frequência nas provas da Quadrix
  (seções 5.2, 5.5 e 6 da análise). Tópico novo, que ainda não está aqui, entra
  com peso 1: aparece, mas não toma vaga de quem a banca cobra mais.
- **edital** — o subitem do edital que o tópico cobre. É o que a geração de
  questões inéditas recebe, para não escrever nada fora dele.

Os mínimos (item do edital): básicos ≥ 10, complementares ≥ 8, específicos ≥ 12
e total ≥ 34, sempre em nota líquida (certo +1, errado −1, branco 0).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Topico:
    nome: str
    peso: float
    edital: str


@dataclass(frozen=True)
class Materia:
    chave: str
    nome: str
    area: str
    # O módulo de estudo de onde saem as questões (`estudo_modulo.nome`).
    modulo: str
    itens: int
    topicos: tuple[Topico, ...]

    def peso(self, topico: str) -> float:
        for t in self.topicos:
            if t.nome == topico:
                return t.peso
        return PESO_TOPICO_NOVO

    def edital_de(self, topico: str) -> str:
        for t in self.topicos:
            if t.nome == topico:
                return t.edital
        return self.nome


PESO_TOPICO_NOVO = 1.0

PT = Materia("pt", "Língua Portuguesa", "basicos", "Língua portuguesa", 20, (
    # Peso = itens de cada tópico nas 14 provas de conselho de 2023 a 2026.
    Topico("Interpretação de texto", 63, "18.2.2.1 — 1.1 Análise de textos variados, incluindo digitais (e-mails, redes sociais) e multimodais (gráficos, tabelas); 1.2 Identificação de tipos textuais"),
    Topico("Coesão e conectivos", 28, "18.2.2.1 — 3.1 Coesão, coerência e uso de conectores"),
    Topico("Análise sintática", 24, "18.2.2.1 — 4.1 Estrutura de orações e períodos; 4.2 Relações de coordenação e subordinação"),
    Topico("Sinônimos, antônimos e sentido das palavras", 20, "18.2.2.1 — 2.2 Significado de palavras (sinônimos, antônimos etc.); 1.2 Denotação e conotação"),
    Topico("Pontuação", 19, "18.2.2.1 — 5.1 Uso correto dos sinais de pontuação"),
    Topico("Reescrita de frases", 18, "18.2.2.1 — 6.1 Reescrita de frases e textos; 6.2 Adequação da linguagem a diferentes contextos"),
    Topico("Classes de palavras", 14, "18.2.2.1 — 2.3 Emprego das classes de palavras e colocação de pronomes"),
    Topico("Concordância verbal e nominal", 11, "18.2.2.1 — 4.3 Concordância verbal e nominal"),
    Topico("Crase", 10, "18.2.2.1 — 4.4 Regência verbal e nominal e uso da crase"),
    Topico("Regência verbal e nominal", 8, "18.2.2.1 — 4.4 Regência verbal e nominal e uso da crase"),
    Topico("Verbo: tempo, modo e voz", 8, "18.2.2.1 — 3.2 Emprego correto de tempos e modos verbais"),
    Topico("Redação oficial", 8, "18.2.2.1 — 7 Redação oficial (Manual de Redação da Presidência da República, 3ª ed.)"),
    Topico("Ortografia e acentuação", 5, "18.2.2.1 — 2.1 Ortografia oficial"),
    Topico("Figuras de linguagem", 3, "18.2.2.1 — 1.2 Identificação de tipos textuais, figuras de linguagem, denotação e conotação"),
))

RLM = Materia("rlm", "Raciocínio Lógico e Matemática", "basicos",
              "Matemática e raciocínio lógico", 10, (
    # Combinatória/probabilidade caiu em 12 de 12 provas e lógica em 11 de 12:
    # juntas rendem 6 a 7 dos 10 itens (seção 5.2).
    Topico("Análise combinatória e probabilidade", 35, "18.2.2.2 — 2.1 Princípios de contagem (arranjos, combinações, permutações); 2.2 Noções de probabilidade"),
    Topico("Lógica proposicional", 20, "18.2.2.2 — 3.3 Proposições e conectivos"),
    Topico("Lógica de argumentação", 15, "18.2.2.2 — 3.1 Estruturas lógicas e argumentação (dedução, indução); 4.1 Raciocínio verbal"),
    Topico("Números e divisibilidade", 7, "18.2.2.2 — 1.1 Operações com conjuntos numéricos"),
    Topico("Estatística básica", 6, "18.2.2.2 — 5.1 Estatística básica (média, moda, mediana); 5.2 Interpretação de gráficos e tabelas"),
    Topico("Conjuntos, diagramas e funções", 5, "18.2.2.2 — 3.2 Diagramas lógicos; 1.3 Funções e equações (1º e 2º graus)"),
    Topico("Razão e proporção", 5, "18.2.2.2 — 1.2 Razão, proporção, porcentagem e regra de três (simples e composta)"),
    Topico("Porcentagem e progressões", 5, "18.2.2.2 — 1.2 Porcentagem; 1.4 Progressões (aritmética e geométrica); 6.1 Juros simples e compostos; 6.2 Descontos e taxas"),
    Topico("Sequências lógicas", 2, "18.2.2.2 — 4.1 Raciocínio matemático e sequencial; 4.2 Orientação no espaço e no tempo"),
))

EN = Materia("en", "Língua Inglesa", "basicos", "Inglês técnico", 10, (
    # ~60% compreensão e ~40% gramática pontual (seção 5.5).
    Topico("Compreensão de texto e vocabulário", 61, "18.2.2.4 — 1 Compreensão de textos (técnicos de TI, ideias principais, gráficos e tabelas); 2 Vocabulário, terminologia de TI e expressões idiomáticas; 5 Manuais, comunicações profissionais e instruções"),
    Topico("Gramática aplicada à leitura", 37, "18.2.2.4 — 3 Aspectos gramaticais (substantivos e artigos, adjetivos e advérbios, pronomes, tempos verbais, modais, preposições e conjunções); 4 Coesão e conectivos lógicos"),
))

# Os 30 complementares (Word, Excel, PowerPoint e IA generativa) entram quando
# houver módulo com esse nome no acervo. As provas da Quadrix quase não têm
# esses itens; o estoque sairá de inéditas.
COMP = Materia("comp", "Office e IA generativa", "complementares",
               "Office e IA generativa — COREN-SP", 30, (
    Topico("Excel", 9, "18.2.3.1 — 2 Microsoft Excel: organização e formatação de planilhas; fórmulas e funções básicas; classificação e filtragem; tabelas e gráficos"),
    Topico("IA generativa", 12, "18.2.3.1 — 4 IA generativa: ferramentas (ChatGPT, Copilot, Gemini, Claude), aplicações, prompts (objetivo, contexto e formato), verificação de precisão e fontes, limitações, supervisão humana e proteção de informações"),
    Topico("Word", 5, "18.2.3.1 — 1 Microsoft Word: criação, edição e formatação; tabelas, cabeçalhos e rodapés; revisão e exportação para PDF"),
    Topico("PowerPoint", 4, "18.2.3.1 — 3 Microsoft PowerPoint: criação e organização de apresentações; formatação; textos, imagens, tabelas e gráficos"),
))

ESP = Materia("esp", "Conhecimentos Específicos", "especificos",
              "Ciência de Dados e IA — COREN-SP", 50, (
    # Itens estimados de cada tópico do 18.2.4.2 (seção 6 da análise).
    Topico("Bancos de dados, DW e integração", 9, "18.2.4.2 — 4 Bancos relacionais e não relacionais, modelagem; DW, data lake e modelagem dimensional; ETL, ELT e APIs REST; pipelines e grandes volumes"),
    Topico("Preparação de dados, IA e aprendizado de máquina", 9, "18.2.4.2 — 6 IA e aprendizado de máquina (supervisionado e não supervisionado, preparação, métricas, sobreajuste e vazamento, redes neurais e PLN, IA generativa, embeddings e RAG); 7 Implantação e monitoramento de modelos"),
    Topico("Estatística, visualização e BI", 9, "18.2.4.2 — 2 Estatística e análise de dados (descritiva, inferência, correlação, regressão, séries temporais, EDA, experimentos); 5 BI e visualização (indicadores, Power BI, Power Query e DAX, dashboards)"),
    Topico("Governança e proteção de dados (LGPD e LAI)", 7, "18.2.4.2 — 8 Governança, segurança e uso responsável de dados: ciclo de vida, linhagem e qualidade; LAI (12.527/2011) e LGPD (13.709/2018); controle de acesso, anonimização e pseudonimização; ética em IA"),
    Topico("Administração pública, ética e legislação Cofen", 7, "18.2.4.2 — 1 Administração pública (princípios), Lei 5.905/1973, Res. Cofen 507/2016 e 768/2024, Lei 14.133/2021 (planejamento, ETP, TR e fiscalização)"),
    Topico("SQL", 6, "18.2.4.2 — 3.3 SQL: consultas, junções, agrupamentos e subconsultas"),
    Topico("Python e programação", 3, "18.2.4.2 — 3.1 Python; 3.2 NumPy e Pandas; 3.4 Git e documentação"),
))

# A ordem do caderno da Quadrix: básicos (Português, RLM, Inglês),
# complementares e específicos.
MATERIAS: tuple[Materia, ...] = (PT, RLM, EN, COMP, ESP)
POR_CHAVE = {m.chave: m for m in MATERIAS}
POR_MODULO = {m.modulo: m for m in MATERIAS}

TOTAL_ITENS = sum(m.itens for m in MATERIAS)  # 120

AREAS = {
    "basicos": "Conhecimentos Básicos",
    "complementares": "Conhecimentos Complementares",
    "especificos": "Conhecimentos Específicos",
}
# Nota líquida mínima de cada área e do total (edital, eliminação).
MINIMOS = {"basicos": 10, "complementares": 8, "especificos": 12}
MINIMO_TOTAL = 34
ITENS_AREA = {a: sum(m.itens for m in MATERIAS if m.area == a) for a in AREAS}
