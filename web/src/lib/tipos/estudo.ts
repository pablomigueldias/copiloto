export type Formato =
  | "multipla_escolha"
  | "certo_errado"
  | "afirmacoes"
  | "negativa"
  | "texto_base"
  | "codigo"
  | "calculo"
  | "flashcard";

export type Alternativa = { letra: string; texto: string };

export type Agenda = {
  proxima_em: string;
  ultima_em: string | null;
  intervalo_dias: number;
  acertos_seguidos: number;
  total_acertos: number;
  total_erros: number;
  estado: "nova" | "aprendendo" | "dominada" | "adiada";
};

export type Questao = {
  id: string;
  formato: Formato;
  modulo: string;
  topico: string;
  topico_id: string;
  /** Nulos na questão inédita — ela não é de banca nenhuma. */
  banca: string | null;
  banca_id: string | null;
  comando: string | null;
  enunciado: string;
  texto_base: string | null;
  texto_base_fonte: string | null;
  codigo: string | null;
  linguagem: string | null;
  alternativas: Alternativa[];
  afirmacoes: string[];
  /** Arquivo em `data/estudo/imagens`; a URL sai de `api.urlImagem()`. */
  imagem: string | null;
  imagem_alt: string | null;
  explicacao: string | null;
  origem: string | null;
  fonte: string | null;
  dificuldade: number;
  agenda: Agenda | null;
  /** Só vem na listagem do acervo. Na fila é `null` — de propósito. */
  gabarito: string | null;
};

export type Resumo = {
  hoje: number;
  de_erro: number;
  novas: number;
  adiadas: number;
  dominadas: number;
  total: number;
  /** Fora do estudo por estarem em banca pausada. Não somem, só não voltam. */
  pausadas: number;
  respondidas_hoje: number;
};

/**
 * Quem aplica a prova, e se eu estou estudando para ela agora.
 *
 * `id` é nulo na linha das inéditas: questão sem banca não se pausa nem se
 * renomeia, e a tela usa a ausência do id para não oferecer os botões.
 */
export type Banca = {
  id: string | null;
  nome: string;
  ativa: boolean;
  ordem: number;
  questoes: number;
  hoje: number;
  dominadas: number;
  com_erro: number;
};

export type TopicoResumo = {
  id: string;
  nome: string;
  /** O tópico do edital de que este é subtópico; `null` = tópico solto. */
  pai: string | null;
  /** O texto do edital que o pai cobre. */
  edital: string | null;
  /** Só as em estudo — banca ou tópico pausado vão para `pausadas`. */
  questoes: number;
  /** Respondidas ao menos uma vez, certo ou errado. */
  feitas: number;
  hoje: number;
  dominadas: number;
  com_erro: number;
  pausadas: number;
  proxima_em: string | null;
  /** `false` = tópico fora do edital, fora da fila até eu retomar. */
  ativo: boolean;
};

export type ModuloResumo = {
  id: string;
  nome: string;
  trilha: string;
  questoes: number;
  hoje: number;
  dominadas: number;
  com_erro: number;
  pausadas: number;
  proxima_em: string | null;
  topicos: TopicoResumo[];
};

export type Resposta = {
  acertou: boolean;
  gabarito: string;
  explicacao: string | null;
  reagendou: boolean;
  proxima_em: string;
  intervalo_dias: number;
  estado: string;
};

export type Tentativa = {
  id: string;
  respondida_em: string;
  acertou: boolean;
  resposta: string | null;
  tentativa_n: number;
  segundos: number | null;
};
