// ── perfil do LinkedIn ──

export type PerfilLinkedin = {
  titulo: string;
  sobre: string;
  cargo_atual: string;
  historico: string;
  foco: "vaga" | "cliente";
  destaques: number;
  recomendacoes: number;
  ativo: boolean;
  banner: boolean;
  foto: boolean;
  competencias: boolean;
  contato: boolean;
};

export type AvaliacaoLinkedin = {
  total: number;
  /** Já vem na ordem do conserto: o que mais perde ponto primeiro. */
  notas: { id: string; rotulo: string; pontos: number; maximo: number; motivo: string }[];
  reescritas: { campo: string; rotulo: string; texto: string; avisos: string[]; faltas: number }[];
  usou_perfil_mestre: boolean;
};

// ── candidaturas ──

export const STATUS_VAGA = [
  "quero_candidatar",
  "candidatei",
  "respondeu",
  "entrevista",
  "fim",
] as const;

export const ROTULO_STATUS: Record<string, string> = {
  quero_candidatar: "quero me candidatar",
  candidatei: "candidatei",
  respondeu: "empresa respondeu",
  entrevista: "entrevista",
  fim: "encerrada",
};

export const ROTULO_EVENTO: Record<string, string> = {
  salva: "vaga salva",
  editada: "dados corrigidos",
  analisada: "vaga analisada",
  gerada: "currículo gerado",
  enviada: "candidatura enviada",
  visualizada: "empresa visualizou",
  respondida: "empresa respondeu",
  entrevista: "entrevista",
  recusada: "não segui no processo",
  followup: "fui atrás de retorno",
  feito: "fiz o que pediram",
  encerrada: "parei de acompanhar",
  sem_retorno: "sem retorno no prazo",
};

/** O que falta eu fazer nesta candidatura — calculado a cada abertura. */
export type PassoVaga = {
  texto: string;
  /** gerar | enviar | aguardar | followup | responder | entrevista | decidir | nenhuma */
  acao: string;
  em: string | null;
  /** `true` = depende de mim agora; `false` = é só esperar. */
  hoje: boolean;
};

export type Certificado = {
  nome: string;
  instituicao: string | null;
  ano: number | null;
  carga: string | null;
  tem_arquivo: boolean;
};

export type Salario = {
  piso: number;
  teto: number;
  pedir: number;
  pedir_pj: number;
  cargo_usado: string;
  nivel: string | null;
  /** A vaga não diz o nível; usei o meu tempo de experiência. */
  nivel_suposto: boolean;
  fontes: {
    site: string;
    url: string;
    cargo: string;
    minimo: number;
    maximo: number;
  }[];
  /** A linha em que a própria vaga fala de salário. */
  na_vaga: string | null;
  em: string;
};

export type MensagemVaga = {
  id: string;
  canal: string;
  remetente: string | null;
  assunto: string | null;
  texto: string;
  recebida_em: string;
  tipo: string | null;
  resumo: string | null;
  prazo: string | null;
  ignorada: boolean;
};

export type EmailSituacao = {
  configurado: boolean;
  usuario: string | null;
  novas: number;
};

export type VagaLinha = {
  id: string;
  titulo: string;
  empresa: string | null;
  status: string;
  match_score: number | null;
  modelo: string | null;
  localizacao: string | null;
  senioridade: string | null;
  tem_curriculo: boolean;
  proximo: PassoVaga | null;
  curriculo_gerado_em: string | null;
  created_at: string;
};

export type EventoVaga = {
  evento: string;
  detalhe: string | null;
  ocorreu_em: string;
};

export type VagaDetalhe = VagaLinha & {
  link: string | null;
  contato_nome: string | null;
  contato_email: string | null;
  notas: string | null;
  descricao: string;
  analise_json: Record<string, unknown> | null;
  match_json: Record<string, unknown> | null;
  curriculo_json: Record<string, unknown> | null;
  historico: EventoVaga[];
  mensagens: MensagemVaga[];
  texto_followup: string;
  salario: Salario | null;
  /** Sites que podem mandar e-mail desta vaga, além da empresa. */
  sites: string[];
  /** Os meus certificados que combinam com esta vaga, o melhor primeiro. */
  certificados: Certificado[];
};

export type Geracao = {
  vaga_id: string;
  curriculo: Record<string, unknown>;
  pdf: string | null;
  rejeitados: string[];
  avisos: string[];
  vaga: VagaLinha | null;
};

export type PedidoDaVaga = {
  nome: string;
  vezes: number;
  das_vagas: number;
  tenho: boolean;
  detalhes: string[];
};

export type Demanda = {
  vagas: number;
  mercado: PedidoDaVaga[];
  projetos: PedidoDaVaga[];
  faltam: PedidoDaVaga[];
};

export type Metricas = {
  funil: Record<string, number>;
  por_status: Record<string, number>;
  taxa_resposta: number | null;
  dias_ate_resposta: number | null;
  followup_vencido: number;
  paradas: Record<string, unknown>[];
  para_fazer: number;
  score_medio: number | null;
};
