/**
 * O cliente da API.
 *
 * Tudo passa por `/api/*` no mesmo host — o `next.config.ts` reescreve para o
 * FastAPI em dev. Isso não é conveniência: o backend autentica por **cookie de
 * sessão**, e cookie de sessão em origem cruzada exige SameSite=None, HTTPS e
 * uma discussão de CORS que não precisa existir num app que roda na minha
 * máquina. Mesma origem, cookie viaja, e acabou.
 *
 * O CSRF segue a convenção do backend: o token está num cookie legível e volta
 * no header em toda mutação.
 */
import type {
  AtividadeCrm,
  CamposCrm,
  ContatoCrm,
  EmpresaCrm,
  NegocioCrm,
  OpcoesCrm,
  PainelCrm,
  Registro,
  TipoRegistro,
  Banca,
  CandidataVault,
  EstadoFormulario,
  EstadoTranscricao,
  FormatoNota,
  Geracao,
  LinkedinGerado,
  Demanda,
  Metricas,
  ModuloResumo,
  FiltroEmpresas,
  LeadDetalhe,
  EscreverResposta,
  EstadoSimulado,
  ResultadoSimulado,
  SimuladoDetalhe,
  LeadLinha,
  PaginaEmpresas,
  PainelBlog,
  PesquisarResposta,
  Plataforma,
  PostDetalhe,
  PostLinha,
  Questao,
  RascunhoGerado,
  Resposta,
  Resumo,
  SituacaoGeracao,
  SituacaoPr,
  Tentativa,
  TrazerResposta,
  TrechoFonte,
  Usuario,
  VagaDetalhe,
  VagaLinha,
  EmailSituacao,
  Salario,
  MensagemVaga,
  VersaoPost,
  VocabularioBlog,
  AvaliacaoLinkedin,
  PerfilLinkedin,
} from "./tipos";

/**
 * O nome do canal por onde toda escrita bem-sucedida se anuncia.
 *
 * `BroadcastChannel` e não evento de `window`: o aviso precisa chegar às
 * **outras abas**, e evento de `window` morre na aba que o disparou. A entrega
 * inclui os outros objetos `BroadcastChannel` da mesma aba (só o remetente não
 * se ouve), então um mecanismo cobre os dois casos.
 */
export const MUTOU = "copiloto:mutou";

// `undefined` no build do servidor, onde não há escrita nenhuma para anunciar.
const canal =
  typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel(MUTOU);

export class ApiErro extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiErro";
  }
}

function cookie(nome: string): string | null {
  if (typeof document === "undefined") return null;
  const achado = document.cookie
    .split("; ")
    .find((c) => c.startsWith(`${nome}=`));
  return achado ? decodeURIComponent(achado.slice(nome.length + 1)) : null;
}

async function req<T>(caminho: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (init?.body) headers.set("Content-Type", "application/json");

  // `__Host-csrf` sob HTTPS, `csrf_token` em http local — os dois nomes que
  // `app/core/auth/csrf.py` pode emitir.
  const csrf = cookie("csrf_token") ?? cookie("__Host-csrf");
  if (csrf) headers.set("X-CSRF-Token", csrf);

  const r = await fetch(`/api${caminho}`, {
    ...init,
    headers,
    credentials: "include",
  });

  if (!r.ok) {
    let detalhe = r.statusText;
    try {
      const corpo = await r.json();
      detalhe = corpo?.detail ?? detalhe;
    } catch {
      /* resposta sem corpo JSON — fica o statusText */
    }
    throw new ApiErro(r.status, detalhe);
  }
  // Toda mutação avisa as telas abertas. Elas mostram contadores que dependem
  // de coisas escritas noutra tela — o módulo que eu apaguei aqui, a questão
  // que eu respondi ali — e recarregá-los só na troca de rota deixava "Eí · 0"
  // no menu depois de o módulo já não existir.
  if (init?.method && init.method !== "GET") canal?.postMessage(caminho);

  if (r.status === 204) return undefined as T;
  return r.json() as Promise<T>;
}

const qs = (p: Record<string, string | number | undefined | null>) => {
  const s = new URLSearchParams();
  for (const [k, v] of Object.entries(p)) {
    if (v !== undefined && v !== null && v !== "") s.set(k, String(v));
  }
  const t = s.toString();
  return t ? `?${t}` : "";
};

export const api = {
  // ── auth ──
  eu: () => req<Usuario>("/auth/me"),
  entrar: (email: string, senha: string) =>
    req<Usuario>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, senha }),
    }),
  sair: () => req<{ mensagem: string }>("/auth/logout", { method: "POST" }),

  // ── simulado do edital ──
  simulado: () => req<EstadoSimulado>("/estudo/simulado-edital"),
  iniciarSimulado: () =>
    req<SimuladoDetalhe>("/estudo/simulado-edital", { method: "POST" }),
  caderno: (id: string) => req<SimuladoDetalhe>(`/estudo/simulado-edital/${id}`),
  /** C, E ou null (em branco: vale 0, em vez do −1 do erro). */
  marcar: (id: string, ordem: number, resposta: "C" | "E" | null) =>
    req<{ ordem: number; resposta: string | null; respondidas: number }>(
      `/estudo/simulado-edital/${id}/${ordem}`,
      { method: "PUT", body: JSON.stringify({ resposta }) },
    ),
  entregar: (id: string) =>
    req<ResultadoSimulado>(`/estudo/simulado-edital/${id}/entregar`, {
      method: "POST",
    }),
  resultado: (id: string) =>
    req<ResultadoSimulado>(`/estudo/simulado-edital/${id}/resultado`),
  /** Dispara a escrita de inéditas (leva minutos; volta na hora). */
  gerarIneditas: (topicos: string[]) =>
    req<{ topicos: string[] }>("/estudo/simulado-edital/ineditas", {
      method: "POST",
      body: JSON.stringify({ topicos }),
    }),

  // ── estudo ──
  resumo: () => req<Resumo>("/estudo/resumo"),
  modulos: () => req<ModuloResumo[]>("/estudo/modulos"),
  bancas: () => req<Banca[]>("/estudo/bancas"),
  /**
   * `ativa: false` tira a banca da fila do dia — e só isso.
   *
   * Nenhuma questão, agenda ou tentativa é tocada, e por isso o botão não
   * pergunta nada antes: é reversível num clique. É o oposto de apagar o
   * módulo, que leva o histórico junto e exige confirmação com o número na mão.
   */
  editarBanca: (id: string, campos: { nome?: string; ativa?: boolean; ordem?: number }) =>
    req<{ id: string; nome: string; ativa: boolean; ordem: number }>(
      `/estudo/bancas/${id}`,
      { method: "PATCH", body: JSON.stringify(campos) },
    ),
  /**
   * Deixa só uma banca em estudo, pausando as outras num clique.
   *
   * Trocar de concurso é uma frase só ("agora é esta"), e dez cliques para
   * dizê-la fazem a pessoa não dizer. O efeito é o mesmo de pausar cada uma à
   * mão — nada é apagado — e `retomarTodasBancas` desfaz.
   */
  focarBanca: (id: string) =>
    req<{ banca: string; bancas_pausadas: number; questoes_pausadas: number }>(
      `/estudo/bancas/${id}/focar`,
      { method: "POST" },
    ),
  retomarTodasBancas: () =>
    req<{ bancas_retomadas: number }>("/estudo/bancas/ativar-todas", {
      method: "POST",
    }),
  /**
   * A figura da questão. É `GET` direto na tag `<img>`, não `fetch`: o arquivo
   * é servido por `StaticFiles` no FastAPI e chega pelo mesmo rewrite `/api/*`
   * do `next.config.ts` que o resto usa.
   */
  urlImagem: (arquivo: string) => `/api/estudo/imagens/${arquivo}`,
  criarModulo: (corpo: { nome: string; trilha: string; ordem?: number }) =>
    req<{ id: string; nome: string; trilha: string; ordem: number }>(
      "/estudo/modulos",
      { method: "POST", body: JSON.stringify(corpo) },
    ),
  editarModulo: (id: string, campos: { nome?: string; trilha?: string }) =>
    req<{ id: string; nome: string; trilha: string; ordem: number }>(
      `/estudo/modulos/${id}`,
      { method: "PATCH", body: JSON.stringify(campos) },
    ),
  /** `forcar` leva as questões e todo o histórico de respostas junto. */
  apagarModulo: (id: string, forcar = false) =>
    req<{ questoes_apagadas: number }>(
      `/estudo/modulos/${id}${forcar ? "?forcar=true" : ""}`,
      { method: "DELETE" },
    ),
  criarTopico: (moduloId: string, corpo: { nome: string; ordem?: number }) =>
    req<{ id: string; modulo_id: string; nome: string; ordem: number }>(
      `/estudo/modulos/${moduloId}/topicos`,
      { method: "POST", body: JSON.stringify(corpo) },
    ),
  editarTopico: (id: string, campos: { nome?: string; ativo?: boolean }) =>
    req<{ id: string; modulo_id: string; nome: string; ordem: number; ativo: boolean }>(
      `/estudo/topicos/${id}`,
      { method: "PATCH", body: JSON.stringify(campos) },
    ),
  apagarTopico: (id: string, forcar = false) =>
    req<{ questoes_apagadas: number }>(
      `/estudo/topicos/${id}${forcar ? "?forcar=true" : ""}`,
      { method: "DELETE" },
    ),
  fila: (
    p: {
      topico_id?: string;
      modulo_id?: string;
      banca_id?: string;
      questao_id?: string;
      todas?: string;
      limite?: number;
    } = {},
  ) =>
    req<{ total: number; itens: Questao[] }>(`/estudo/fila${qs(p)}`),
  questoes: (
    p: {
      topico_id?: string;
      modulo_id?: string;
      banca_id?: string;
      busca?: string;
      limite?: number;
      offset?: number;
    } = {},
  ) => req<{ total: number; itens: Questao[] }>(`/estudo/questoes${qs(p)}`),
  questao: (id: string) => req<Questao>(`/estudo/questoes/${id}`),
  responder: (
    id: string,
    corpo: { resposta: string; tentativa_n?: number; segundos?: number },
  ) =>
    req<Resposta>(`/estudo/questoes/${id}/responder`, {
      method: "POST",
      body: JSON.stringify(corpo),
    }),
  adiar: (id: string, dias?: number) =>
    req<{ proxima_em: string; intervalo_dias: number; estado: string }>(
      `/estudo/questoes/${id}/adiar`,
      { method: "POST", body: JSON.stringify({ dias: dias ?? null }) },
    ),
  historico: (id: string) =>
    req<Tentativa[]>(`/estudo/questoes/${id}/historico`),
  editarQuestao: (id: string, campos: Record<string, unknown>) =>
    req<Questao>(`/estudo/questoes/${id}`, {
      method: "PATCH",
      body: JSON.stringify(campos),
    }),
  /** Uma questão só. Leva o histórico de tentativas dela junto, e devolve quantas. */
  apagarQuestao: (id: string) =>
    req<{ tentativas_apagadas: number }>(`/estudo/questoes/${id}`, {
      method: "DELETE",
    }),
  criarQuestao: (corpo: Record<string, unknown>) =>
    req<Questao>("/estudo/questoes", {
      method: "POST",
      body: JSON.stringify(corpo),
    }),

  // ── CRM comercial ──
  empresas: (f: FiltroEmpresas) =>
    req<PaginaEmpresas>(
      `/comercial/empresas${qs({
        termo: f.termo ?? "psic",
        segmento: f.segmento ?? "clinica_especialidade",
        bairro: f.bairro || undefined,
        so_com_email: String(f.so_com_email ?? true),
        incluir_no_crm: String(f.incluir_no_crm ?? true),
        limite: 50,
        offset: f.offset ?? 0,
      })}`,
    ),
  trazerEmpresas: (ids: number[], confirmarPessoaFisica = false) =>
    req<TrazerResposta>("/comercial/empresas/trazer", {
      method: "POST",
      body: JSON.stringify({ ids, confirmar_pessoa_fisica: confirmarPessoaFisica }),
    }),

  leads: () => req<LeadLinha[]>("/comercial/leads"),
  lead: (id: number) => req<LeadDetalhe>(`/comercial/leads/${id}`),
  /** Pesquisador: lê o site público da clínica e monta a ficha, com fonte. */
  pesquisarLead: (id: number, site?: string) =>
    req<PesquisarResposta>(`/comercial/leads/${id}/pesquisar`, {
      method: "POST",
      body: JSON.stringify({ site: site || null }),
    }),
  /** Redator: escreve o e-mail 1 ou o lembrete como rascunho na ficha. Não envia. */
  escreverLead: (id: number, tipo: "email_frio" | "lembrete_frio") =>
    req<EscreverResposta>(`/comercial/leads/${id}/escrever`, {
      method: "POST",
      body: JSON.stringify({ tipo }),
    }),
  /** Marca o rascunho como enviado pelo webmail do comercial@. */
  envieiLead: (id: number, rascunhoId: number) =>
    req<LeadDetalhe>(`/comercial/leads/${id}/enviei`, {
      method: "POST",
      body: JSON.stringify({ rascunho_id: rascunhoId }),
    }),
  editarRascunho: (id: number, rascunhoId: number, texto: string) =>
    req<LeadDetalhe>(`/comercial/leads/${id}/rascunhos/${rascunhoId}`, {
      method: "PUT",
      body: JSON.stringify({ texto }),
    }),
  descartarRascunho: (id: number, rascunhoId: number) =>
    req<LeadDetalhe>(`/comercial/leads/${id}/rascunhos/${rascunhoId}`, {
      method: "DELETE",
    }),

  // ── o cadastro do CRM: empresa, contato, negócio (o lead), atividade ──
  crmOpcoes: () => req<OpcoesCrm>("/comercial/crm/opcoes"),
  crmPainel: () => req<PainelCrm>("/comercial/crm/painel"),
  crmEmpresas: (p: { busca?: string; status?: string } = {}) =>
    req<{ total: number; itens: EmpresaCrm[] }>(
      `/comercial/crm/empresas${qs(p)}`,
    ),
  crmContatos: (p: { busca?: string; empresa_id?: number } = {}) =>
    req<{ total: number; itens: ContatoCrm[] }>(
      `/comercial/crm/contatos${qs(p)}`,
    ),
  crmNegocios: (p: { busca?: string; empresa_id?: number } = {}) =>
    req<NegocioCrm[]>(`/comercial/crm/negocios${qs(p)}`),
  crmAtividades: (p: { situacao?: string; lead_id?: number } = {}) =>
    req<AtividadeCrm[]>(`/comercial/crm/atividades${qs(p)}`),
  crmRegistro: (tipo: TipoRegistro, id: number) =>
    req<Registro>(`/comercial/crm/${tipo}/${id}`),
  crmCriar: (tipo: TipoRegistro, campos: CamposCrm) =>
    req<{ id: number }>(`/comercial/crm/${tipo}`, {
      method: "POST",
      body: JSON.stringify({ campos }),
    }),
  /** Parcial: só os campos que vão no corpo são gravados. */
  crmEditar: (tipo: TipoRegistro, id: number, campos: CamposCrm) =>
    req<Registro>(`/comercial/crm/${tipo}/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ campos }),
    }),
  crmExcluir: (tipo: TipoRegistro, id: number) =>
    req<void>(`/comercial/crm/${tipo}/${id}`, { method: "DELETE" }),
  /** Estágio só anda pela regra: transição proibida volta 409 com o motivo. */
  crmMover: (id: number, para: string, motivo?: string) =>
    req<Registro>(`/comercial/crm/negocio/${id}/mover`, {
      method: "POST",
      body: JSON.stringify({ para, motivo: motivo || null }),
    }),
  crmRegistrar: (id: number, texto: string, canal = "nota", direcao?: string) =>
    req<Registro>(`/comercial/crm/negocio/${id}/registrar`, {
      method: "POST",
      body: JSON.stringify({ texto, canal, direcao: direcao ?? null }),
    }),

  avaliarLinkedin: (corpo: PerfilLinkedin) =>
    req<AvaliacaoLinkedin>("/linkedin/perfil", { method: "POST", body: JSON.stringify(corpo) }),

  // ── candidaturas (o router tem prefixo `/api/vagas`: a vaga é a entidade,
  //    a candidatura é o que eu faço com ela) ──
  vagas: (p: Record<string, string | number | undefined> = {}) =>
    req<{ total: number; itens: VagaLinha[] }>(`/vagas${qs(p)}`),
  vaga: (id: string) => req<VagaDetalhe>(`/vagas/${id}`),
  colarVaga: (corpo: {
    descricao: string;
    titulo?: string | null;
    empresa?: string | null;
    link?: string | null;
    fonte?: string | null;
  }) => req<VagaLinha>("/vagas", { method: "POST", body: JSON.stringify(corpo) }),
  editarVaga: (id: string, campos: Record<string, unknown>) =>
    req<VagaDetalhe>(`/vagas/${id}`, {
      method: "PATCH",
      body: JSON.stringify(campos),
    }),
  apagarVaga: (id: string) => req<void>(`/vagas/${id}`, { method: "DELETE" }),
  analisarVaga: (id: string) =>
    req<VagaDetalhe>(`/vagas/${id}/analisar?forcar=true`, { method: "POST" }),
  gerarCurriculo: (id: string, reanalisar = false) =>
    req<Geracao>(`/vagas/${id}/curriculo${qs({ reanalisar: reanalisar ? "true" : "" })}`, {
      method: "POST",
    }),
  curriculoTexto: (id: string) =>
    req<{ vaga_id: string; texto: string }>(`/vagas/${id}/curriculo.txt`),
  salvarCurriculo: (id: string, texto: string) =>
    req<{ vaga_id: string; texto: string; pdf: string | null }>(
      `/vagas/${id}/curriculo`,
      { method: "PUT", body: JSON.stringify({ texto }) },
    ),
  registrarEvento: (id: string, evento: string, detalhe?: string) =>
    req<VagaLinha>(`/vagas/${id}/evento`, {
      method: "POST",
      body: JSON.stringify({ evento, detalhe: detalhe ?? null }),
    }),
  pesquisarSalario: (id: string) =>
    req<Salario>(`/vagas/${id}/salario`, { method: "POST" }),
  colarMensagem: (id: string, texto: string) =>
    req<MensagemVaga>(`/vagas/${id}/mensagem`, {
      method: "POST",
      body: JSON.stringify({ texto, canal: "whatsapp" }),
    }),
  mensagensSemVaga: () => req<MensagemVaga[]>("/vagas/mensagens"),
  vincularMensagem: (id: string, vaga_id: string | null) =>
    req<void>(`/vagas/mensagens/${id}/vaga`, {
      method: "POST",
      body: JSON.stringify({ vaga_id }),
    }),
  desfazerMensagem: (id: string) =>
    req<void>(`/vagas/mensagens/${id}/desfazer`, { method: "POST" }),
  situacaoEmail: () => req<EmailSituacao>("/vagas/email"),
  lerEmail: () => req<EmailSituacao>("/vagas/email", { method: "POST" }),
  metricasVagas: () => req<Metricas>("/vagas/metricas"),
  demandaVagas: () => req<Demanda>("/vagas/demanda"),
  /** O PDF é `GET` e abre no visualizador — o mesmo arquivo que o ATS lê. */
  urlCertificado: (nome: string) =>
    `/api/vagas/certificado?nome=${encodeURIComponent(nome)}`,
  urlCurriculoPdf: (id: string) => `/api/vagas/${id}/curriculo.pdf`,

  // ── preencher a candidatura no navegador ──
  estadoFormulario: () => req<EstadoFormulario>("/formulario"),
  abrirFormulario: (alvo: { vaga_id: string | null; plataforma_id: string | null }) =>
    req<EstadoFormulario>("/formulario/abrir", {
      method: "POST",
      body: JSON.stringify({
        ...alvo,
        largura: Math.floor(screen.availWidth / 2),
        altura: screen.availHeight,
      }),
    }),
  responderCampo: (campo: string, valor: string, guardar: boolean) =>
    req<EstadoFormulario>("/formulario/responder", {
      method: "POST",
      body: JSON.stringify({ campo, valor, guardar }),
    }),
  rascunharCampo: (campo: string) =>
    req<{ texto: string; avisos: string[] }>("/formulario/rascunho", {
      method: "POST",
      body: JSON.stringify({ campo }),
    }),
  cadastrarTodos: (tipo: string) =>
    req<EstadoFormulario>("/formulario/cadastrar", {
      method: "POST",
      body: JSON.stringify({ tipo }),
    }),
  pausarFormulario: (pausado: boolean) =>
    req<EstadoFormulario>("/formulario/pausa", {
      method: "POST",
      body: JSON.stringify({ pausado }),
    }),
  liberarSite: (site: string) =>
    req<EstadoFormulario>("/formulario/liberar", {
      method: "POST",
      body: JSON.stringify({ site }),
    }),
  guardarEstrutura: () => req<void>("/formulario/estrutura", { method: "POST" }),
  fecharFormulario: () => req<EstadoFormulario>("/formulario/fechar", { method: "POST" }),
  arquivosFormulario: () => req<{ valor: string; nome: string }[]>("/formulario/arquivos"),
  plataformas: () => req<Plataforma[]>("/plataformas"),
  criarPlataforma: (corpo: { nome: string; link: string }) =>
    req<Plataforma>("/plataformas", { method: "POST", body: JSON.stringify(corpo) }),
  plataformaAtualizada: (id: string) =>
    req<void>(`/plataformas/${id}/atualizada`, { method: "POST" }),
  apagarPlataforma: (id: string) => req<void>(`/plataformas/${id}`, { method: "DELETE" }),

  // ── a redação (posts do blog) ──
  posts: (estado?: string) =>
    req<{ total: number; por_estado: Record<string, number>; itens: PostLinha[] }>(
      `/blog${qs({ estado, limite: 200 })}`,
    ),
  post: (id: string) => req<PostDetalhe>(`/blog/${id}`),
  criarPost: (corpo: {
    titulo: string;
    pilar?: string | null;
    corpo?: string;
    origem?: Record<string, string>[];
  }) => req<PostDetalhe>("/blog", { method: "POST", body: JSON.stringify(corpo) }),
  /**
   * PATCH parcial: só o que vai no corpo é gravado.
   *
   * É por isso que o autosave manda `{corpo}` sozinho sem apagar a descrição —
   * o backend usa `exclude_unset`, e mandar o objeto inteiro a cada tecla faria
   * duas abas abertas sobrescreverem uma à outra.
   */
  salvarPost: (id: string, campos: Record<string, unknown>) =>
    req<PostDetalhe>(`/blog/${id}`, {
      method: "PATCH",
      body: JSON.stringify(campos),
    }),
  /** `pronto` é o único estado com portão: 409 quando falta camada. */
  estadoPost: (id: string, estado: string) =>
    req<PostDetalhe>(`/blog/${id}/estado`, {
      method: "POST",
      body: JSON.stringify({ estado }),
    }),
  previaPost: (id: string) => req<{ mdx: string }>(`/blog/${id}/previa`),
  /**
   * A prévia renderizada: escreve o rascunho no repo do blog, manda o blog
   * regerar o índice e devolve a URL do `next dev` dele.
   *
   * Não é o painel que desenha o post — é o blog. Renderizar MDX aqui exigiria
   * um segundo renderizador (Shiki, KaTeX, Mermaid, os componentes do blog), e
   * o dia em que os dois discordassem seria o dia em que a prévia passaria a
   * mentir sem avisar.
   */
  previaNoSitePost: (id: string) =>
    req<{
      url: string;
      caminho: string;
      servidor_de_pe: boolean;
      aviso: string | null;
    }>(`/blog/${id}/previa-no-site`, { method: "POST" }),
  versoesPost: (id: string) => req<VersaoPost[]>(`/blog/${id}/versoes`),
  /** Escreve o .mdx no repo do blog. Não faz commit — isso continua sendo meu. */
  exportarPost: (id: string) =>
    req<{ caminho: string; bytes: number }>(`/blog/${id}/exportar`, {
      method: "POST",
    }),
  /**
   * Abre o PR do post: branch da `origin/main`, commit **só** do .mdx dele,
   * push e PR. Não mergeia — publicar é outro botão, de propósito.
   */
  abrirPrPost: (id: string) =>
    req<{ pr_numero: number; pr_url: string; branch: string }>(`/blog/${id}/pr`, {
      method: "POST",
    }),
  situacaoPrPost: (id: string) => req<SituacaoPr>(`/blog/${id}/pr`),
  /** Fecha o PR na main. Recusa (422) enquanto os checks não estiverem verdes. */
  publicarPost: (id: string) =>
    req<{ pr_numero: number; url: string }>(`/blog/${id}/publicar`, {
      method: "POST",
    }),
  vocabularioBlog: () => req<VocabularioBlog>("/blog/vocabulario"),
  /** Como vai o blog e o que fazer agora — tudo do banco, sem rede. */
  painelBlog: () => req<PainelBlog>("/blog/painel"),
  situacaoGeracao: () => req<SituacaoGeracao>("/blog/geracao"),
  /** Notas `blog: ideia`, só das pastas liberadas do vault. */
  vaultBlog: () => req<CandidataVault[]>("/blog/vault"),
  importarNota: (caminho: string) =>
    req<PostDetalhe>("/blog/vault", { method: "POST", body: JSON.stringify({ caminho }) }),
  /** Exatamente o que iria para o modelo, já sem caminho, IP nem token. */
  fontePost: (id: string) => req<TrechoFonte[]>(`/blog/${id}/fonte`),
  gerarRascunho: (id: string) => req<RascunhoGerado>(`/blog/${id}/gerar`, { method: "POST" }),
  gerarLinkedin: (id: string) => req<LinkedinGerado>(`/blog/${id}/linkedin`, { method: "POST" }),
  linkedinPostado: (id: string) =>
    req<PostDetalhe>(`/blog/${id}/linkedin/postado`, { method: "POST" }),

  // ── transcrição ──
  estadoTranscricao: () => req<EstadoTranscricao>("/transcricao/estado"),
  destinosTranscricao: () =>
    req<{ pastas: string[]; tags: string[]; vault: string }>(
      "/transcricao/destinos",
    ),
  iniciarTranscricao: (fonte: "sistema" | "mic", formato: FormatoNota) =>
    req<EstadoTranscricao>("/transcricao/iniciar", {
      method: "POST",
      body: JSON.stringify({ fonte, formato }),
    }),
  mudarFormato: (formato: FormatoNota) =>
    req<EstadoTranscricao>("/transcricao/formato", {
      method: "POST",
      body: JSON.stringify({ formato }),
    }),
  lerYoutube: (link: string, formato?: FormatoNota) =>
    req<EstadoTranscricao>("/transcricao/youtube", {
      method: "POST",
      body: JSON.stringify({ link, formato }),
    }),
  pararTranscricao: () =>
    req<EstadoTranscricao>("/transcricao/parar", { method: "POST" }),
  cortarTrecho: (indice: number) =>
    req<EstadoTranscricao>(`/transcricao/trecho/${indice}`, { method: "DELETE" }),
  salvarNota: (corpo: {
    titulo: string;
    pasta: string;
    tags: string[];
    nome_arquivo?: string | null;
  }) =>
    req<{ caminho: string; chunks: number }>("/transcricao/salvar", {
      method: "POST",
      body: JSON.stringify(corpo),
    }),
  descartarTranscricao: () =>
    req<void>("/transcricao/descartar", { method: "POST" }),

  painel: (blocos?: string) =>
    req<Record<string, unknown>>(`/painel${qs({ blocos })}`),
};
