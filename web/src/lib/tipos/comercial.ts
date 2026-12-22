// ── CRM comercial (/comercial) ──

export type EmpresaLinha = {
  id: number;
  nome: string;
  segmento: string | null;
  bairro: string | null;
  pessoa_fisica: boolean;
  cnes: string | null;
  emails: string[];
  telefones: string[];
  /** Lead aberto no CRM, se já foi trazida. */
  lead_id: number | null;
};

export type PaginaEmpresas = { total: number; itens: EmpresaLinha[] };

export type FiltroEmpresas = {
  termo?: string;
  segmento?: string;
  bairro?: string;
  so_com_email?: boolean;
  incluir_no_crm?: boolean;
  offset?: number;
};

export type TrazerResposta = {
  trazidos: number[];
  /** estabelecimento → por que ficou de fora */
  pulados: Record<string, string>;
};

export type LeadLinha = {
  id: number;
  nome: string;
  estagio: string;
  email: string | null;
  /** A clínica publica o e-mail no próprio site (regras-prospeccao §4). */
  email_confirmado: boolean;
  site: string | null;
  proxima_acao: string | null;
  pesquisado_em: string | null;
  criado_em: string;
};

export type FatoFicha = { valor: string | number | boolean; fonte: string };

export type FichaDados = {
  site: string;
  paginas: string[];
  emails: FatoFicha[];
  whatsapp: FatoFicha | null;
  agendamento_online: FatoFicha | null;
  psicologos_crp: FatoFicha | null;
  o_que_faz: FatoFicha | null;
  gancho: FatoFicha | null;
  com_javascript?: string[];
  parou_porque?: string;
};

export type Interacao = {
  id: number;
  canal: string;
  direcao: string;
  tipo: string | null;
  texto: string | null;
  dados: FichaDados | null;
  criado_em: string;
};

export type TarefaCrm = {
  id: number;
  tipo: string;
  vence_em: string;
  feita_em: string | null;
};

export type LeadDetalhe = LeadLinha & {
  email_fonte: string | null;
  telefone: string | null;
  estabelecimento_id: number | null;
  interacoes: Interacao[];
  tarefas: TarefaCrm[];
  rascunhos: RascunhoCrm[];
};

/** Um texto do Redator esperando o envio. Enviado, vira interação. */
export type RascunhoCrm = {
  id: number;
  tipo: "email_frio" | "lembrete_frio";
  assunto: string;
  corpo: string;
  avisos: string[];
  problemas: string[];
  criada_em: string;
};

export type EscreverResposta = {
  rascunho_id: number;
  avisos: string[];
  lead: LeadDetalhe;
};

export type PesquisarResposta = {
  status: "ok" | "sem_site" | "site_fora" | "nao_e_da_clinica";
  email_confirmado: boolean;
  mensagem: string;
  lead: LeadDetalhe;
};

// ── o cadastro do CRM (empresa, contato, negócio, atividade) ──

export type TipoRegistro = "empresa" | "contato" | "negocio" | "atividade";

export type OpcoesCrm = Record<
  "estagio" | "status_empresa" | "origem" | "tipo_tarefa" | "canal",
  Record<string, string>
>;

export type CampoRegistro = {
  /** Nulo quando o campo só se lê aqui. */
  campo: string | null;
  rotulo: string;
  tipo: string;
  valor: string | number | boolean | null;
  exibicao: string;
  opcoes: { valor: string; rotulo: string }[];
};

export type LinkRegistro = {
  tipo: TipoRegistro;
  id: number;
  nome: string;
  sub: string | null;
};

export type EventoLinha = {
  quando: string;
  tipo: "interacao" | "transicao";
  canal: string | null;
  direcao: string | null;
  rotulo: string | null;
  texto: string | null;
  lead_id: number;
  negocio_nome: string | null;
};

export type Registro = {
  tipo: TipoRegistro;
  id: number;
  titulo: string;
  campos: CampoRegistro[];
  grupos: { titulo: string; tipo: TipoRegistro; itens: LinkRegistro[] }[];
  notas: string | null;
  linha_do_tempo: EventoLinha[];
  valores: Record<string, string | number | boolean | null>;
};

export type EmpresaCrm = {
  id: number;
  nome: string;
  status: string;
  segmento: string | null;
  site: string | null;
  email: string | null;
  telefone: string | null;
  bairro: string | null;
  cidade: string | null;
  uf: string | null;
  estabelecimento_id: number | null;
  n_contatos: number;
  n_negocios: number;
};

export type ContatoCrm = {
  id: number;
  nome: string;
  cargo: string | null;
  decisor: boolean;
  email: string | null;
  telefone: string | null;
  linkedin: string | null;
  empresa_id: number | null;
  empresa_nome: string | null;
};

export type NegocioCrm = {
  id: number;
  nome: string;
  estagio: string;
  origem: string;
  valor_estimado: number | null;
  empresa_id: number | null;
  empresa_nome: string | null;
  contato_id: number | null;
  contato_nome: string | null;
  email: string | null;
  email_confirmado: boolean;
  proxima_acao: string | null;
  proxima_em: string | null;
  motivo_perda: string | null;
  tarefas_abertas: number;
  pode_ir: string[];
  criado_em: string;
  atualizado_em: string;
};

export type AtividadeCrm = {
  id: number;
  tipo: string;
  descricao: string | null;
  vence_em: string;
  feita_em: string | null;
  atrasada: boolean;
  lead_id: number;
  negocio_nome: string;
  negocio_estagio: string;
  empresa_id: number | null;
  empresa_nome: string | null;
};

export type PainelCrm = {
  negocios_abertos: number;
  valor_aberto: number;
  ganhos: number;
  valor_ganho: number;
  perdidos: number;
  por_estagio: {
    estagio: string;
    rotulo: string;
    total: number;
    valor: number;
  }[];
  tarefas_abertas: number;
  tarefas_atrasadas: number;
  tarefas_hoje: number;
  empresas: number;
  clientes: number;
  contatos: number;
  motivos_perda: { motivo: string; total: number }[];
  proximas: AtividadeCrm[];
};

export type CamposCrm = Record<string, string | number | boolean | null>;
