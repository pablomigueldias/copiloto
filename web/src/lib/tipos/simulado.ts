// ── simulado do edital (COREN-SP 2026, C/E) ──

export type Materia = "pt" | "rlm" | "en" | "comp" | "esp";
export type Area = "basicos" | "complementares" | "especificos";

export type SimuladoResumo = {
  id: string;
  numero: number;
  estado: "em_andamento" | "finalizado";
  iniciado_em: string;
  finalizado_em: string | null;
  duracao_s: number | null;
  total: number;
  respondidas: number;
  certos: number | null;
  erros: number | null;
  brancos: number | null;
  /** certos − erros (edital, 11.4.3). */
  liquido: number | null;
  /** O mínimo de 34/120, proporcional aos itens deste simulado. */
  corte: number;
  materias: string[];
};

export type GeracaoInedita = {
  estado: "gerando" | "ok" | "erro";
  criadas: number | null;
  erro: string | null;
  em: string;
};

export type TopicoQuadro = {
  id: string;
  nome: string;
  itens: number;
  questoes: number;
  ineditas: number;
  falta: number;
  geracao: GeracaoInedita | null;
};

export type MateriaQuadro = {
  materia: Materia;
  nome: string;
  area: Area;
  itens_edital: number;
  itens: number;
  topicos: TopicoQuadro[];
};

export type Placar = {
  itens: number;
  certos: number;
  erros: number;
  brancos: number;
  liquido: number;
};

export type CelulaSemana = (Placar & { aproveitamento: number }) | null;

export type Desempenho = {
  /** Segunda-feira de cada semana, ISO. */
  semanas: string[];
  topicos: {
    topico: string;
    materia: Materia;
    materia_nome: string;
    semanas: CelulaSemana[];
  }[];
};

export type EstadoSimulado = {
  em_andamento: SimuladoResumo | null;
  proximo: { itens: number; materias: MateriaQuadro[]; corte: number };
  faltam: { materia: Materia; nome: string; itens: number; tem_modulo: boolean; topicos: string[] }[];
  total_edital: number;
  historico: SimuladoResumo[];
  desempenho: Desempenho;
};

/** A questão como o simulado a manda: sem gabarito até entregar. */
export type QuestaoProva = {
  id: string;
  formato: string;
  comando: string | null;
  enunciado: string;
  texto_base: string | null;
  texto_base_fonte: string | null;
  codigo: string | null;
  linguagem: string | null;
  alternativas: { letra: string; texto: string }[];
  afirmacoes: string[];
  imagem: string | null;
  imagem_alt: string | null;
  banca: string | null;
  origem: string | null;
  gabarito: string | null;
  explicacao: string | null;
};

export type ItemSimulado = {
  ordem: number;
  materia: Materia;
  materia_nome: string;
  topico: string | null;
  revisao: boolean | null;
  resposta: "C" | "E" | null;
  acertou: boolean | null;
  questao: QuestaoProva;
};

export type SimuladoDetalhe = SimuladoResumo & { itens: ItemSimulado[] };

export type ResultadoSimulado = SimuladoResumo & {
  areas: (Placar & {
    area: Area;
    nome: string;
    corte: number;
    minimo_edital: number;
    itens_edital: number;
  })[];
  materias_resultado: (Placar & {
    materia: Materia;
    nome: string;
    topicos: (Placar & { topico: string })[];
  })[];
  minimo_total: number;
  itens: ItemSimulado[];
};
