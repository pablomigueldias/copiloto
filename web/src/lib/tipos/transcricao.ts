// ── transcrição ──

export type TrechoVivo = {
  indice: number;
  segundo: number;
  relogio: string;
  texto: string;
  /** Pré-marcado, nunca removido sozinho — anúncio aparece em aula de marketing. */
  anuncio: boolean;
  /** Já entrou num bloco reescrito: cortar agora obrigaria a refazer a reescrita. */
  processado: boolean;
};

export type SugestaoNota = {
  titulo: string;
  resumo: string;
  destaques: string[];
  pasta: string;
  tags: string[];
  conceitos: string[];
  corrigidos: string[];
  nome_arquivo: string;
  palavras: number;
};

/** Nota de aula, ou plano do que fazer (vai para Pessoal/Projeto). */
export type FormatoNota = "estudo" | "projeto";

export type EstadoTranscricao = {
  /** ocioso | gravando | processando | revisar */
  estado: string;
  etapa: string | null;
  fonte: string;
  formato: FormatoNota;
  /** O título do vídeo, quando veio de um link do YouTube. */
  titulo?: string | null;
  segundos: number;
  palavras: number;
  bloco: number;
  blocos: number;
  trechos: TrechoVivo[];
  erro: string | null;
  sugestao: SugestaoNota | null;
};
