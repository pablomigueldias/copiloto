// ── A redação (app/dominios/blog/) ───────────────────────────────────────────

export type EstadoPost =
  | "pauta"
  | "rascunho"
  | "pronto"
  | "publicado"
  | "arquivado";

/** O público que cada camada atende. `todos` é o fechamento. */
export type PublicoPost =
  | "entusiasta"
  | "cliente"
  | "tecnico"
  | "recrutador"
  | "todos";

export type Sinal = {
  ok: boolean;
  texto: string;
  /** O que fazer quando está vermelho. A regra mora no sistema, não na memória. */
  dica: string | null;
};

export type Camada = {
  id: string;
  rotulo: string;
  publico: PublicoPost;
  pergunta: string;
  ok: boolean;
  sinais: Sinal[];
};

export type Diagnostico = {
  camadas: Camada[];
  camadas_ok: boolean;
  falta: string[];
  frontmatter_erros: string[];
  exportavel: boolean;
  palavras: number;
  minutos: number;
  /** Os `{{FALTA: …}}` abertos. Bloqueiam o `pronto`. */
  faltas: string[];
  alteracoes_nao_publicadas: boolean;
};

export type Check = {
  nome: string;
  /** SUCCESS | FAILURE | PENDENTE | … — o que o GitHub devolveu. */
  resultado: string;
  url: string | null;
};

export type SituacaoPr = {
  /** false = post ainda sem PR. Diferente de "existe e está pendente". */
  existe: boolean;
  estado: string | null;
  url?: string | null;
  checks: Check[];
  checks_verdes: boolean;
  merge_status?: string | null;
  mergeavel: boolean;
};

export type PostLinha = {
  id: string;
  slug: string | null;
  titulo: string;
  descricao: string | null;
  estado: EstadoPost;
  pilar: string | null;
  tags: string[];
  palavras: number;
  camadas_ok: boolean;
  data_publicacao: string | null;
  exportado_em: string | null;
  pr_numero: number | null;
  pr_url: string | null;
  publicado_em: string | null;
  linkedin_em: string | null;
  linkedin_postado_em: string | null;
  /** Post no ar editado aqui e ainda não republicado. */
  alteracoes_nao_publicadas: boolean;
  /** A data da última correção que foi ao ar. */
  atualizado: string | null;
  /** Há PR aberto esperando o merge (post novo ou atualização). */
  pr_aberto: boolean;
  updated_at: string;
};

export type PostDetalhe = PostLinha & {
  corpo: string;
  /** Nunca vai para o MDX: é o que eu não publico. */
  notas: string | null;
  origem: Record<string, string>[];
  linkedin_texto: string | null;
  diagnostico: Diagnostico;
  created_at: string;
};

// ── Etapa 12: vault, geração, distribuição e o painel da redação ──

export type CandidataVault = {
  /** Relativo ao vault. É o que vai para `origem`. */
  caminho: string;
  titulo: string;
  pilar: string | null;
  tags: string[];
  palavras: number;
  trecho: string;
  /** A pauta que já nasceu desta nota, se houver. */
  post_id: string | null;
};

export type SituacaoGeracao = {
  disponivel: boolean;
  /** Por que não dá para gerar agora (sem chave, teto do mês). */
  motivo: string | null;
  modelo: string;
};

export type RascunhoGerado = {
  rodadas: number;
  /** O que a régua ainda reprova depois das voltas. */
  pendentes: string[];
  faltas: string[];
  palavras: number;
};

export type Abertura = { formula: number; nome: string; texto: string; escolhida: boolean };

export type LinkedinGerado = {
  texto: string;
  pendentes: string[];
  aberturas: Abertura[];
  motivo: string;
};

export type TrechoFonte = { rotulo: string; texto: string };


export type TipoPasso =
  | "publicar"
  | "pr"
  | "linkedin"
  | "escrever"
  | "gerar"
  | "origem"
  | "pauta"
  | "calendario";

export type Passo = {
  tipo: TipoPasso;
  titulo: string;
  detalhe: string;
  post_id: string | null;
  /** O rótulo do botão. Sem ele, o passo é só aviso. */
  acao: string | null;
};

export type PainelBlog = {
  hoje: string;
  funil: Record<EstadoPost, number>;
  m4: { publicados: number; minimo: number; completo: number };
  cadencia: {
    ultimos_30_dias: number;
    dias_desde_ultimo: number | null;
    ultimo: string | null;
  };
  pilares: { pilar: string; publicados: number; na_fila: number; dias_sem_post: number | null }[];
  calendario: {
    terca: string;
    posts: { id: string; titulo: string; estado: EstadoPost; data: string | null }[];
  }[];
  parados: { id: string; titulo: string; dias: number | null }[];
  divulgacao_ativa: boolean;
  gerar: SituacaoGeracao;
  candidatas_vault: number;
  proximos: Passo[];
};

export type VersaoPost = {
  numero: number;
  titulo: string;
  palavras: number;
  criada_em: string;
};

export type VocabularioBlog = {
  pilares: string[];
  tags: string[];
  tags_max: number;
  /** [mínimo, máximo] de caracteres, como o schema do blog exige. */
  titulo: [number, number];
  descricao: [number, number];
};
