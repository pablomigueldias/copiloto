"use client";

import { useCallback, useEffect, useState } from "react";

import { Dialogo } from "@/components/Dialogo";
import { api } from "@/lib/api";
import { abrirPainel } from "@/lib/janelaVaga";
import {
  ROTULO_EVENTO,
  ROTULO_STATUS,
  STATUS_VAGA,
  type MensagemVaga,
  type Salario,
  type VagaDetalhe,
} from "@/lib/tipos";

const CAMPOS: [keyof VagaDetalhe, string][] = [
  ["titulo", "Título"],
  ["empresa", "Empresa"],
  ["link", "Link"],
  ["localizacao", "Localização"],
  ["modelo", "Modelo"],
  ["senioridade", "Senioridade"],
  ["contato_nome", "Contato"],
  ["contato_email", "E-mail do contato"],
];

function haQuanto(iso: string): string {
  const s = Math.round((Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return "agora";
  if (s < 3600) return `há ${Math.floor(s / 60)} min`;
  if (s < 86400) return `há ${Math.floor(s / 3600)} h`;
  return `há ${Math.floor(s / 86400)} d`;
}

function Tags({ itens, prefixo }: { itens?: unknown; prefixo?: string }) {
  const lista = Array.isArray(itens) ? (itens as string[]) : [];
  if (!lista.length)
    return <p className="m-0 text-[13px] text-neutral-500">—</p>;
  return (
    <div className="flex flex-wrap gap-[6px]">
      {lista.map((x, i) => (
        <span key={i} className="tag tag-neutral">
          {prefixo}
          {String(x)}
        </span>
      ))}
    </div>
  );
}

function Secao({
  titulo,
  children,
}: {
  titulo: string;
  children: React.ReactNode;
}) {
  return (
    <section className="border-t border-divider pt-4">
      <h3 className="m-0 mb-3 text-[15px]">{titulo}</h3>
      {children}
    </section>
  );
}

const quando = (iso: string) =>
  new Intl.DateTimeFormat("pt-BR", {
    weekday: "short",
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(iso));

/** As quatro etapas em linha; encerrada é fim de qualquer uma delas. */
function Etapas({ status }: { status: string }) {
  if (status === "fim")
    return <span className="tag tag-neutral self-start">encerrada</span>;
  const etapas = ["salva", "candidatei", "respondeu", "entrevista"];
  const atual = Math.max(0, etapas.indexOf(status));
  return (
    <ol className="m-0 grid list-none grid-cols-4 gap-2 p-0" aria-label="Etapas">
      {etapas.map((e, i) => (
        <li
          key={e}
          aria-current={i === atual ? "step" : undefined}
          className={`border-t-2 pt-2 text-[12px] ${
            i <= atual ? "border-accent text-text" : "border-divider text-neutral-500"
          }`}
        >
          {e}
        </li>
      ))}
    </ol>
  );
}

/** Busca de pessoas no LinkedIn: o contato da vaga, ou quem recruta na empresa. */
const buscaRecrutador = (empresa: string, contato: string | null) =>
  "https://www.linkedin.com/search/results/people/?keywords=" +
  encodeURIComponent(`${contato || "recrutador"} ${empresa.split(" / ")[0]}`);

const reais = (v: number) =>
  v.toLocaleString("pt-BR", {
    style: "currency",
    currency: "BRL",
    maximumFractionDigits: 0,
  });

function Pretensao({
  s,
  onOk,
  onErro,
}: {
  s: Salario;
  onOk: (t: string) => void;
  onErro: (t: string, e?: unknown) => void;
}) {
  return (
    <div className="card mb-3">
      <span className="card-kicker">coloque no formulário (CLT, por mês)</span>
      <div className="flex flex-wrap items-center gap-3">
        <span className="tnum text-[26px] text-accent-300">{reais(s.pedir)}</span>
        <button
          type="button"
          className="btn btn-ghost px-2 py-1 text-[12px]"
          onClick={() =>
            navigator.clipboard
              .writeText(String(s.pedir))
              .then(() => onOk("Valor copiado"))
              .catch((e) => onErro("Não consegui copiar", e))
          }
        >
          copiar
        </button>
      </div>
      {s.na_vaga && (
        <p className="m-0 text-[13px] [overflow-wrap:anywhere]">
          A própria vaga diz: “{s.na_vaga}”. Siga esse valor.
        </p>
      )}
      <p className="m-0 text-[13px] text-muted">
        O mercado paga de {reais(s.piso)} a {reais(s.teto)}. Abaixo disso é
        pouco; acima, pode te tirar do processo.
      </p>
      {s.nivel_suposto && (
        <p className="m-0 text-[13px] text-muted">
          A vaga não informa o nível. Calculei como {s.nivel}, pelo seu tempo de
          experiência.
        </p>
      )}
      <p className="m-0 text-[13px] text-muted">
        Se for PJ, peça cerca de {reais(s.pedir_pj)}: não há férias, 13º, FGTS
        nem benefícios.
      </p>
      <details>
        <summary className="cursor-pointer text-[12px] text-neutral-500">
          de onde vem ({s.fontes.length} fontes, {haQuanto(s.em)})
        </summary>
        <p className="m-0 mt-2 text-[12.5px] text-neutral-500">
          Cargo pesquisado: {s.cargo_usado}
        </p>
        <ul className="m-0 mt-2 flex list-none flex-col gap-2 p-0 text-[12.5px]">
          {s.fontes.map((f) => (
            <li key={f.url} className="[overflow-wrap:anywhere]">
              <a href={f.url} target="_blank" rel="noreferrer">
                {f.site}
              </a>{" "}
              <span className="text-neutral-500">
                {f.cargo}: {reais(f.minimo)} a {reais(f.maximo)}
              </span>
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}

function Mensagem({
  m,
  ocupado,
  onDesfazer,
}: {
  m: MensagemVaga;
  ocupado: boolean;
  onDesfazer: () => void;
}) {
  return (
    <li className={`card ${m.ignorada ? "opacity-60" : ""}`}>
      <div className="flex flex-wrap items-baseline gap-2 text-[12px] text-neutral-500">
        <span>{m.canal === "email" ? "e-mail" : "WhatsApp"}</span>
        <span className="tnum">{quando(m.recebida_em)}</span>
        {m.ignorada && <span>não conta mais</span>}
      </div>
      <div className="text-[13.5px]">{m.resumo ?? m.assunto ?? "sem resumo"}</div>
      <details>
        <summary className="cursor-pointer text-[12px] text-neutral-500">
          ver a mensagem
        </summary>
        <p className="m-0 mt-2 whitespace-pre-wrap text-[12.5px] text-muted [overflow-wrap:anywhere]">
          {m.texto}
        </p>
      </details>
      {!m.ignorada && (
        <button
          type="button"
          disabled={ocupado}
          onClick={onDesfazer}
          className="btn btn-ghost self-start px-2 py-1 text-[12px]"
        >
          entendeu errado, desfazer
        </button>
      )}
    </li>
  );
}

export function GavetaVaga({
  vagaId,
  analisando = false,
  onFechar,
  onMudou,
  onErro,
  onOk,
}: {
  vagaId: string;
  /** A tela já está analisando esta vaga: não deixa pedir de novo. */
  analisando?: boolean;
  onFechar: () => void;
  onMudou: () => void;
  onErro: (msg: string, e: unknown) => void;
  onOk: (msg: string) => void;
}) {
  const [vaga, setVaga] = useState<VagaDetalhe | null>(null);
  const [rascunho, setRascunho] = useState<Record<string, string>>({});
  const [fazendo, setOcupado] = useState<string | null>(null);
  const ocupado = fazendo ?? (analisando ? "analisar" : null);
  const [curriculo, setCurriculo] = useState<string | null>(null);
  const [apagando, setApagando] = useState(false);
  const [resposta, setResposta] = useState("");

  const carregar = useCallback(
    (): Promise<void> =>
      api
        .vaga(vagaId)
        .then((v) => {
          setVaga(v);
          setRascunho({});
        })
        .catch((e: Error) => onErro("Não consegui abrir a vaga", e)),
    [vagaId, onErro],
  );

  useEffect(() => {
    void carregar();
  }, [carregar]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && curriculo === null && !apagando) onFechar();
    };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, [onFechar, curriculo, apagando]);

  const roda = async (
    chave: string,
    fn: () => Promise<unknown>,
    sucesso: string,
    falha: string,
  ) => {
    setOcupado(chave);
    try {
      await fn();
      onOk(sucesso);
      await carregar();
      onMudou();
    } catch (e) {
      onErro(falha, e);
    } finally {
      setOcupado(null);
    }
  };

  const salvarCampos = () => {
    const campos = Object.fromEntries(
      Object.entries(rascunho).filter(([, v]) => v !== undefined),
    );
    if (!Object.keys(campos).length) return;
    void roda(
      "campos",
      () => api.editarVaga(vagaId, campos),
      "Vaga corrigida",
      "Não consegui salvar",
    );
  };

  if (!vaga) {
    return (
      <div className="fixed inset-0 z-50 flex justify-end bg-[rgb(0_0_0/55%)]">
        <aside className="h-full w-[min(620px,100%)] border-l border-divider bg-bg p-6 text-[13px] text-neutral-500">
          carregando…
        </aside>
      </div>
    );
  }

  const analise = (vaga.analise_json ?? {}) as Record<string, unknown>;
  const match = (vaga.match_json ?? {}) as Record<string, unknown>;
  const cur = (vaga.curriculo_json ?? {}) as Record<string, unknown>;
  const sujo = Object.keys(rascunho).length > 0 || resposta.trim().length > 0;
  const passo = vaga.proximo;
  const evento = (nome: string, sucesso: string) =>
    void roda(
      `ev-${nome}`,
      () => api.registrarEvento(vagaId, nome),
      sucesso,
      "Não consegui registrar",
    );

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-[rgb(0_0_0/55%)]"
      onClick={() => !sujo && onFechar()}
      role="presentation"
    >
      <aside
        className="elev-lg flex h-full w-[min(620px,100%)] flex-col overflow-y-auto border-l border-divider bg-bg"
        onClick={(e) => e.stopPropagation()}
      >
        <header className="sticky top-0 z-10 flex items-center gap-3 border-b border-divider bg-bg px-6 py-4">
          <div className="min-w-0">
            <div className="truncate text-[15px]">{vaga.titulo}</div>
            <div className="truncate text-[12px] text-neutral-500">
              {vaga.empresa ?? "sem empresa"}
              {vaga.match_score !== null
                ? ` · aderência ${vaga.match_score}/100`
                : ""}
            </div>
          </div>
          {vaga.link && (
            <button
              type="button"
              onClick={() => abrirPainel({ vaga: vaga.id })}
              className="btn btn-secondary ml-auto flex-none px-3 py-1 text-[13px]"
            >
              Preencher candidatura
            </button>
          )}
          <button
            type="button"
            onClick={onFechar}
            className={`btn btn-ghost px-2 py-1 text-[13px] ${vaga.link ? "" : "ml-auto"}`}
          >
            fechar
          </button>
        </header>

        <div className="flex flex-col gap-5 px-6 py-5">
          {/* ── onde está e o que fazer ── */}
          <Etapas status={vaga.status} />
          {passo && (
            <div
              className="card"
              style={
                passo.hoje
                  ? {
                      background:
                        "color-mix(in srgb, var(--color-accent) 11%, var(--color-surface))",
                    }
                  : undefined
              }
            >
              <span className="card-kicker">próximo passo</span>
              <div className="text-[15px]">{passo.texto}</div>
              {passo.em && passo.hoje && passo.acao !== "followup" && (
                <div className="tnum text-[13px] text-accent-300">
                  {quando(passo.em)}
                </div>
              )}
              {passo.acao === "followup" && (
                <pre className="m-0 whitespace-pre-wrap rounded-[8px] border border-divider p-3 font-sans text-[13px] text-muted">
                  {vaga.texto_followup}
                </pre>
              )}
              <div className="flex flex-wrap gap-2">
                {passo.acao === "enviar" && (
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={ocupado !== null}
                    onClick={() => evento("enviada", "Candidatura registrada")}
                  >
                    já me candidatei
                  </button>
                )}
                {passo.acao === "gerar" && (
                  <button
                    type="button"
                    className="btn btn-secondary"
                    disabled={ocupado !== null}
                    onClick={() => evento("enviada", "Candidatura registrada")}
                  >
                    já me candidatei por fora
                  </button>
                )}
                {passo.acao === "followup" && (
                  <>
                    {!vaga.contato_email && /^https?:/i.test(vaga.link ?? "") && (
                      <a
                        className="btn btn-primary"
                        href={vaga.link!}
                        target="_blank"
                        rel="noreferrer"
                      >
                        abrir a vaga
                      </a>
                    )}
                    {!vaga.contato_email && vaga.empresa && (
                      <a
                        className="btn btn-secondary"
                        href={buscaRecrutador(vaga.empresa, vaga.contato_nome)}
                        target="_blank"
                        rel="noreferrer"
                      >
                        achar recrutador no LinkedIn
                      </a>
                    )}
                    <button
                      type="button"
                      className={`btn ${vaga.contato_email ? "btn-primary" : "btn-secondary"}`}
                      onClick={() =>
                        navigator.clipboard
                          .writeText(vaga.texto_followup)
                          .then(() => onOk("Mensagem copiada"))
                          .catch((e) => onErro("Não consegui copiar", e))
                      }
                    >
                      copiar mensagem
                    </button>
                    <button
                      type="button"
                      className="btn btn-secondary"
                      disabled={ocupado !== null}
                      onClick={() => evento("followup", "Registrado, agora é aguardar")}
                    >
                      {vaga.contato_email ? "já mandei" : "já fui atrás"}
                    </button>
                  </>
                )}
                {(passo.acao === "responder" || passo.acao === "entrevista") && (
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={ocupado !== null}
                    onClick={() => evento("feito", "Feito, agora é aguardar")}
                  >
                    já fiz
                  </button>
                )}
                {passo.acao === "decidir" && (
                  <button
                    type="button"
                    className="btn btn-secondary"
                    disabled={ocupado !== null}
                    onClick={() => evento("encerrada", "Candidatura encerrada")}
                  >
                    encerrar candidatura
                  </button>
                )}
              </div>
            </div>
          )}

          {/* ── quanto pedir ── */}
          <Secao titulo="Pretensão salarial">
            {vaga.salario && <Pretensao s={vaga.salario} onOk={onOk} onErro={onErro} />}
            <button
              type="button"
              className="btn btn-secondary"
              disabled={ocupado !== null}
              onClick={() =>
                void roda(
                  "salario",
                  () => api.pesquisarSalario(vagaId),
                  "Faixa salarial pesquisada",
                  "Não consegui pesquisar o salário",
                )
              }
            >
              {ocupado === "salario"
                ? "pesquisando, leva até 1 minuto…"
                : vaga.salario
                  ? "pesquisar de novo"
                  : "quanto devo pedir?"}
            </button>
          </Secao>

          {/* ── certificados ── */}
          {vaga.certificados.length > 0 && (
            <Secao titulo="Certificados para colocar">
              <p className="m-0 mb-3 text-[12.5px] text-neutral-500">
                Os seus que combinam com esta vaga. Se só couberem alguns, siga a
                ordem.
              </p>
              <ol className="m-0 flex flex-col gap-2 pl-5 text-[13.5px]">
                {vaga.certificados.map((c) => (
                  <li key={c.nome}>
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0 [overflow-wrap:anywhere]">
                        {c.nome}
                        <div className="text-[12px] text-neutral-500">
                          {[c.instituicao, c.ano, c.carga].filter(Boolean).join(" · ")}
                        </div>
                      </div>
                      {c.tem_arquivo && (
                        <a
                          href={api.urlCertificado(c.nome)}
                          download
                          aria-label={`Baixar ${c.nome}`}
                          className="btn btn-secondary flex-none px-[10px] py-[4px] text-[12.5px]"
                        >
                          baixar
                        </a>
                      )}
                    </div>
                  </li>
                ))}
              </ol>
              <button
                type="button"
                className="btn btn-secondary mt-3"
                onClick={() =>
                  navigator.clipboard
                    .writeText(
                      vaga.certificados
                        .map((c) =>
                          [c.nome, c.instituicao, c.ano, c.carga]
                            .filter(Boolean)
                            .join(" - "),
                        )
                        .join("\n"),
                    )
                    .then(() => onOk("Certificados copiados"))
                    .catch((e) => onErro("Não consegui copiar", e))
                }
              >
                copiar lista
              </button>
            </Secao>
          )}

          {/* ── o que a empresa disse ── */}
          <Secao titulo="Respostas da empresa">
            {(vaga.empresa || vaga.sites.length > 0) && (
              <p className="m-0 mb-3 text-[12.5px] text-neutral-500">
                Reconheço e-mails de:{" "}
                {[vaga.empresa, ...vaga.sites].filter(Boolean).join(", ")}
              </p>
            )}
            <label
              className="card-kicker mb-[5px] block text-neutral-400"
              htmlFor="resposta"
            >
              Chegou resposta no WhatsApp? Cole aqui
            </label>
            <textarea
              id="resposta"
              className="input min-h-[80px] resize-y text-[13.5px]"
              value={resposta}
              onChange={(e) => setResposta(e.target.value)}
              placeholder="A mensagem como veio. A etapa e o próximo passo se atualizam."
            />
            <button
              type="button"
              className="btn btn-secondary mt-2"
              disabled={ocupado !== null || resposta.trim().length < 5}
              onClick={() =>
                void roda(
                  "resposta",
                  async () => {
                    await api.colarMensagem(vagaId, resposta.trim());
                    setResposta("");
                  },
                  "Resposta registrada",
                  "Não consegui registrar",
                )
              }
            >
              {ocupado === "resposta" ? "lendo…" : "registrar resposta"}
            </button>
            {vaga.mensagens.length > 0 && (
              <ul className="m-0 mt-4 flex list-none flex-col gap-3 p-0">
                {vaga.mensagens.map((m) => (
                  <Mensagem
                    key={m.id}
                    m={m}
                    ocupado={ocupado !== null}
                    onDesfazer={() =>
                      void roda(
                        "desfazer",
                        () => api.desfazerMensagem(m.id),
                        "Desfeito",
                        "Não consegui desfazer",
                      )
                    }
                  />
                ))}
              </ul>
            )}
          </Secao>

          {/* ── ações ── */}
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={ocupado !== null}
              onClick={() =>
                roda(
                  "gerar",
                  () => api.gerarCurriculo(vagaId, true),
                  "Currículo gerado — confira o PDF",
                  "Não consegui gerar",
                )
              }
              className="btn btn-primary"
            >
              {ocupado === "gerar" ? "gerando…" : "analisar + gerar currículo"}
            </button>
            <button
              type="button"
              disabled={ocupado !== null}
              onClick={() =>
                roda(
                  "analisar",
                  () => api.analisarVaga(vagaId),
                  "Requisitos extraídos e aderência recalculada",
                  "Não consegui analisar",
                )
              }
              className="btn btn-secondary"
            >
              {ocupado === "analisar" ? "analisando…" : "só analisar"}
            </button>
            {vaga.curriculo_gerado_em && (
              <a
                href={api.urlCurriculoPdf(vagaId)}
                target="_blank"
                rel="noopener"
                className="btn btn-secondary"
              >
                ver PDF
              </a>
            )}
          </div>

          {/* ── status ── */}
          <div className="flex flex-wrap items-center gap-3">
            <label className="card-kicker text-neutral-400" htmlFor="status">
              Corrigir etapa
            </label>
            <select
              id="status"
              className="input max-w-[210px]"
              value={vaga.status}
              onChange={(e) =>
                roda(
                  "status",
                  () => api.editarVaga(vagaId, { status: e.target.value }),
                  "Etapa atualizada",
                  "Não consegui mudar a etapa",
                )
              }
            >
              {STATUS_VAGA.map((s) => (
                <option key={s} value={s}>
                  {ROTULO_STATUS[s]}
                </option>
              ))}
            </select>
          </div>

          {/* ── campos ── */}
          <Secao titulo="Dados da vaga">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {CAMPOS.map(([nome, rotulo]) => (
                <div key={nome} className="flex flex-col gap-[5px]">
                  <label
                    className="card-kicker text-neutral-400"
                    htmlFor={`campo-${nome}`}
                  >
                    {rotulo}
                  </label>
                  <input
                    id={`campo-${nome}`}
                    className="input"
                    value={
                      rascunho[nome] ?? ((vaga[nome] as string | null) ?? "")
                    }
                    onChange={(e) =>
                      setRascunho((r) => ({ ...r, [nome]: e.target.value }))
                    }
                  />
                </div>
              ))}
            </div>
            <div className="mt-3 flex flex-col gap-[5px]">
              <label className="card-kicker text-neutral-400" htmlFor="notas">
                Minhas notas
              </label>
              <textarea
                id="notas"
                className="input min-h-[70px] resize-y"
                value={rascunho.notas ?? (vaga.notas ?? "")}
                onChange={(e) =>
                  setRascunho((r) => ({ ...r, notas: e.target.value }))
                }
              />
            </div>
            {Object.keys(rascunho).length > 0 && (
              <div className="mt-3 flex items-center gap-3">
                <button
                  type="button"
                  disabled={ocupado !== null}
                  onClick={salvarCampos}
                  className="btn btn-primary"
                >
                  {ocupado === "campos" ? "salvando…" : "salvar correções"}
                </button>
                <button
                  type="button"
                  onClick={() => setRascunho({})}
                  className="btn btn-ghost"
                >
                  descartar
                </button>
              </div>
            )}
          </Secao>

          {/* ── análise ── */}
          <Secao titulo="Análise da vaga">
            {vaga.analise_json ? (
              <div className="flex flex-col gap-3">
                <div className="tnum text-[13px] text-muted">
                  aderência{" "}
                  <span className="text-accent">
                    {vaga.match_score ?? "—"}
                  </span>
                  /100
                </div>
                <div>
                  <div className="card-kicker mb-[6px]">
                    requisitos obrigatórios
                  </div>
                  <Tags itens={analise.obrigatorios} />
                </div>
                <div>
                  <div className="card-kicker mb-[6px]">o que eu já tenho</div>
                  <Tags itens={match.destaques} prefixo="✓ " />
                </div>
                <div>
                  <div className="card-kicker mb-[6px]">
                    o que falta — vira lista de estudo
                  </div>
                  <Tags itens={match.gaps} prefixo="· " />
                </div>
              </div>
            ) : (
              <p className="m-0 text-[13.5px] text-neutral-500">
                Ainda não analisada — use o botão acima.
              </p>
            )}
          </Secao>

          {/* ── currículo ── */}
          {vaga.curriculo_gerado_em && (
            <Secao titulo="Currículo">
              <div className="tnum mb-2 text-[13px] text-muted">
                gerado {haQuanto(vaga.curriculo_gerado_em)}
                {cur.titulo ? ` · ${String(cur.titulo)}` : ""}
              </div>
              {Array.isArray(cur.avisos) &&
                (cur.avisos as string[]).map((a, i) => (
                  <div key={i} className="mb-1 text-[12.5px] text-accent-300">
                    ⚠ {a}
                  </div>
                ))}
              {Array.isArray(cur.rejeitados) &&
              (cur.rejeitados as string[]).length ? (
                <>
                  <div className="card-kicker mb-[6px] mt-2">
                    a anti-alucinação derrubou
                  </div>
                  <Tags itens={cur.rejeitados} />
                </>
              ) : (
                <p className="m-0 mt-1 text-[12.5px] text-neutral-500">
                  nada rejeitado pela anti-alucinação ✓
                </p>
              )}

              {curriculo === null ? (
                <button
                  type="button"
                  disabled={ocupado !== null}
                  onClick={async () => {
                    setOcupado("abrir-cv");
                    try {
                      setCurriculo((await api.curriculoTexto(vagaId)).texto);
                    } catch (e) {
                      onErro("Não consegui abrir o currículo", e);
                    } finally {
                      setOcupado(null);
                    }
                  }}
                  className="btn btn-secondary mt-3"
                >
                  {ocupado === "abrir-cv" ? "abrindo…" : "editar currículo"}
                </button>
              ) : (
                <div className="mt-3">
                  <textarea
                    className="input min-h-[320px] resize-y font-mono text-[12.5px] leading-[1.6]"
                    value={curriculo}
                    onChange={(e) => setCurriculo(e.target.value)}
                    aria-label="currículo em texto"
                  />
                  <p className="m-0 my-2 text-[12px] leading-[1.5] text-neutral-500">
                    O PDF sai deste texto. Seção que você reescrever de um jeito
                    que o parser não reconheça fica como estava — o texto nunca
                    é jogado fora. A anti-alucinação não roda aqui: quem escreveu
                    foi você, que é a autoridade sobre o próprio currículo.
                  </p>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      disabled={ocupado !== null}
                      onClick={() =>
                        roda(
                          "salvar-cv",
                          async () => {
                            const r = await api.salvarCurriculo(
                              vagaId,
                              curriculo,
                            );
                            setCurriculo(r.texto);
                          },
                          "Currículo salvo e PDF reimpresso",
                          "Não consegui salvar",
                        )
                      }
                      className="btn btn-primary"
                    >
                      {ocupado === "salvar-cv"
                        ? "salvando…"
                        : "salvar e reimprimir"}
                    </button>
                    <button
                      type="button"
                      onClick={() => setCurriculo(null)}
                      className="btn btn-ghost"
                    >
                      cancelar
                    </button>
                  </div>
                </div>
              )}
            </Secao>
          )}

          {/* ── eventos ── */}
          <Secao titulo="Histórico">
            <div className="mb-3 flex flex-wrap gap-[6px]">
              {["visualizada", "recusada"].map((ev) => (
                <button
                  key={ev}
                  type="button"
                  disabled={ocupado !== null}
                  onClick={() => evento(ev, "Registrado")}
                  className="btn btn-secondary px-[10px] py-[4px] text-[12.5px]"
                >
                  {ROTULO_EVENTO[ev]}
                </button>
              ))}
            </div>
            {vaga.historico.length === 0 ? (
              <p className="m-0 text-[13px] text-neutral-500">
                Sem eventos ainda.
              </p>
            ) : (
              <ul className="m-0 flex list-none flex-col gap-[6px] p-0">
                {[...vaga.historico].reverse().map((e, i) => (
                  <li key={i} className="flex items-baseline gap-3 text-[13px]">
                    <span className="h-[6px] w-[6px] flex-none rounded-full bg-accent-700" />
                    <span className="flex-none">{ROTULO_EVENTO[e.evento] ?? e.evento}</span>
                    {e.detalhe && (
                      <span className="text-neutral-500">{e.detalhe}</span>
                    )}
                    <span className="tnum ml-auto flex-none text-[12px] text-neutral-500">
                      {haQuanto(e.ocorreu_em)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Secao>

          {/* ── descrição ── */}
          <Secao titulo="Descrição colada">
            <textarea
              className="input min-h-[160px] resize-y text-[13px] leading-[1.6]"
              value={rascunho.descricao ?? vaga.descricao}
              onChange={(e) =>
                setRascunho((r) => ({ ...r, descricao: e.target.value }))
              }
              aria-label="descrição da vaga"
            />
            <p className="m-0 mt-2 text-[12px] text-neutral-500">
              Corrigir aqui e reanalisar é o caminho quando o extrator leu a
              vaga errado.
            </p>
          </Secao>

          <div className="border-t border-divider pt-4">
            <button
              type="button"
              onClick={() => setApagando(true)}
              className="btn btn-ghost text-[13px]"
            >
              apagar esta vaga
            </button>
          </div>
        </div>

        {apagando && (
          <Dialogo
            titulo="Apagar a vaga?"
            descricao="O histórico de eventos vai junto, e isso é irreversível."
            confirmar="apagar"
            perigo
            onCancelar={() => setApagando(false)}
            onConfirmar={async () => {
              setApagando(false);
              try {
                await api.apagarVaga(vagaId);
                onOk("Vaga apagada");
                onMudou();
                onFechar();
              } catch (e) {
                onErro("Não consegui apagar", e);
              }
            }}
          />
        )}
      </aside>
    </div>
  );
}
