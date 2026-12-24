"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";

import { Aviso } from "@/components/Dialogo";
import { Cabecalho } from "@/components/ui";
import { api } from "@/lib/api";
import { useAvisos } from "@/lib/avisos";
import type { EstadoFormulario, Plataforma, VagaDetalhe } from "@/lib/tipos";

import { CampoPendente } from "./CampoPendente";

const FASE: Record<EstadoFormulario["fase"], string> = {
  fechado: "A janela está fechada.",
  abrindo: "Abrindo a página…",
  login: "O site pediu login. Entre na janela ao lado; eu continuo depois.",
  lendo: "Lendo o formulário…",
  preenchendo: "Preenchendo…",
  esperando: "Tudo o que eu sei está preenchido. Avance na janela quando quiser.",
  sua_vez: "Sua vez: continuo quando você parar de mexer na página.",
  parado: "Pausado.",
  liberar: "A página foi para outro site.",
  erro: "Não consegui ler esta página.",
};

const ADICIONAR = { exp: "experiências", form: "formações", curso: "cursos" } as const;

const PENDENTES = ["perguntar", "diferente", "falhou"];

function lista(v: unknown): string[] {
  return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : [];
}

function Painel() {
  const params = useSearchParams();
  const router = useRouter();
  const vagaId = params.get("vaga");
  const plataformaId = params.get("plataforma");

  const [vaga, setVaga] = useState<VagaDetalhe | null>(null);
  const [plataforma, setPlataforma] = useState<Plataforma | null>(null);
  const [estado, setEstado] = useState<EstadoFormulario | null>(null);
  const [arquivos, setArquivos] = useState<{ valor: string; nome: string }[]>([]);
  const [fazendo, setFazendo] = useState<string | null>(null);
  const { aviso, ok, falhou, fechar } = useAvisos();
  const vivo = useRef(true);

  useEffect(() => {
    vivo.current = true;
    const ler = () => api.estadoFormulario().then((e) => vivo.current && setEstado(e)).catch(() => {});
    void ler();
    const t = setInterval(ler, 1500);
    return () => {
      vivo.current = false;
      clearInterval(t);
    };
  }, []);

  useEffect(() => {
    api.arquivosFormulario().then(setArquivos).catch(() => {});
    if (vagaId) api.vaga(vagaId).then(setVaga).catch((e) => falhou("Não carreguei a vaga", e));
    if (plataformaId)
      api
        .plataformas()
        .then((ps) => setPlataforma(ps.find((p) => p.id === plataformaId) ?? null))
        .catch((e) => falhou("Não carreguei a plataforma", e));
  }, [vagaId, plataformaId, falhou]);

  const fazer = useCallback(
    async (nome: string, acao: () => Promise<void>, erro: string) => {
      setFazendo(nome);
      try {
        await acao();
      } catch (e) {
        falhou(erro, e);
      } finally {
        setFazendo(null);
      }
    },
    [falhou],
  );

  const comecar = () =>
    fazer(
      vaga && !vaga.curriculo_json ? "preparar" : "abrir",
      async () => {
        if (vagaId && vaga && !vaga.curriculo_json) {
          await api.gerarCurriculo(vagaId, true);
          setVaga(await api.vaga(vagaId));
          setArquivos(await api.arquivosFormulario());
        }
        setEstado(await api.abrirFormulario({ vaga_id: vagaId, plataforma_id: plataformaId }));
      },
      "Não consegui começar",
    );

  const proxima = (concluir: boolean) =>
    fazer(
      "proxima",
      async () => {
        if (vagaId) {
          if (concluir) await api.registrarEvento(vagaId, "enviada");
          const { itens } = await api.vagas({ status: "quero_candidatar", limite: 200 });
          const i = itens.findIndex((v) => v.id === vagaId);
          const outra = itens[i + 1];
          if (outra) return router.push(`/candidaturas/preencher?vaga=${outra.id}`);
          ok("Era a última vaga da fila");
        } else if (plataformaId) {
          if (concluir) await api.plataformaAtualizada(plataformaId);
          const outra = (await api.plataformas()).find((p) => p.desatualizada && p.id !== plataformaId);
          if (outra) return router.push(`/candidaturas/preencher?plataforma=${outra.id}`);
          ok("As outras plataformas estão em dia");
        }
      },
      "Não consegui seguir",
    );

  // A janela pode ainda estar na vaga anterior.
  const desta =
    !!estado?.aberto &&
    (vagaId ? estado.vaga_id === vagaId : estado.plataforma_id === plataformaId);
  const campos = desta ? estado.campos : [];
  const pendentes = campos.filter((c) => PENDENTES.includes(c.situacao));
  const conferir = campos.filter((c) => c.situacao === "conferir");
  const prontos = campos.filter((c) => c.situacao === "preenchido");
  const analise = vaga?.analise_json ?? {};
  const match = vaga?.match_json ?? {};

  if (!vagaId && !plataformaId)
    return <p className="p-6 text-[14px]">Abra esta tela pelo botão de uma vaga ou plataforma.</p>;

  return (
    <div className="mx-auto max-w-[760px] px-5 py-7">
      <Cabecalho>{plataformaId ? "atualizar cadastro" : "candidatura"}</Cabecalho>
      <h1 className="m-0 mb-1 text-[24px]">{vaga?.titulo ?? plataforma?.nome ?? "…"}</h1>
      <p className="m-0 mb-5 break-all text-[13px] text-neutral-500">
        {vaga
          ? [vaga.empresa, vaga.match_score != null && `aderência ${vaga.match_score}/100`]
              .filter(Boolean).join(" · ")
          : plataforma?.link}
      </p>

      <div className="card mb-5 flex flex-col gap-3" aria-live="polite">
        <div className="text-[15px]">
          {fazendo === "preparar"
            ? "Analisando a vaga e gerando o currículo. Leva alguns minutos."
            : fazendo === "abrir"
              ? "Abrindo a vaga. Se o Chrome perguntar, clique em Permitir."
              : desta
                ? estado.escrevendo && estado.fase === "esperando"
                  ? "Escrevendo as respostas pelo seu perfil. Leva cerca de um minuto…"
                  : FASE[estado.fase]
                : "Pronto para começar."}
        </div>
        {desta && estado.aviso && <div className="text-[13px] text-accent-300">{estado.aviso}</div>}
        {desta && estado.pedir_site && (
          <div className="flex flex-wrap items-center gap-2 text-[13.5px]">
            <span>
              Posso preencher seus dados em <strong>{estado.pedir_site}</strong>?
            </span>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() =>
                void fazer(
                  "liberar",
                  async () => setEstado(await api.liberarSite(estado.pedir_site)),
                  "Não liberei",
                )
              }
            >
              Pode preencher
            </button>
          </div>
        )}
        {desta && !estado.pausado && (
          <div className="flex flex-wrap gap-2">
            {(["exp", "form", "curso"] as const)
              .filter((t) => estado.adicionar[t])
              .map((t) => (
                <button
                  key={t}
                  type="button"
                  className="btn btn-secondary"
                  disabled={fazendo !== null}
                  onClick={() =>
                    void fazer(
                      "cadastrar",
                      async () => setEstado(await api.cadastrarTodos(t)),
                      "Não comecei",
                    )
                  }
                >
                  Continuar a cadastrar {ADICIONAR[t]} ({estado.adicionar[t]})
                </button>
              ))}
          </div>
        )}
        <div className="flex flex-wrap gap-2">
          {!desta ? (
            <button
              type="button"
              className="btn btn-primary"
              disabled={fazendo !== null || (!!vagaId && !vaga)}
              onClick={() => void comecar()}
            >
              {vaga && !vaga.curriculo_json ? "Preparar currículo e abrir" : "Abrir e preencher"}
            </button>
          ) : (
            <>
              <button
                type="button"
                className="btn btn-primary"
                disabled={fazendo !== null}
                onClick={() => void proxima(true)}
              >
                {vagaId ? "Enviei, próxima" : "Atualizei, próxima"}
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() =>
                  void fazer(
                    "pausa",
                    async () => setEstado(await api.pausarFormulario(!estado.pausado)),
                    "Não consegui pausar",
                  )
                }
              >
                {estado.pausado ? "Continuar" : "Pausar"}
              </button>
            </>
          )}
          <button
            type="button"
            className="btn btn-ghost"
            disabled={fazendo !== null}
            onClick={() => void proxima(false)}
          >
            Pular
          </button>
          {desta && (
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() =>
                void fazer(
                  "estrutura",
                  async () => {
                    await api.guardarEstrutura();
                    ok("Página guardada para eu corrigir a leitura");
                  },
                  "Não guardei a página",
                )
              }
            >
              Faltou um campo
            </button>
          )}
          {estado?.aberto && (
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() =>
                void fazer("fechar", async () => setEstado(await api.fecharFormulario()), "Não fechei")
              }
            >
              Fechar a vaga
            </button>
          )}
        </div>
      </div>

      {pendentes.length > 0 && (
        <section className="mb-6">
          <h2 className="m-0 mb-3 text-[17px]">Falta você ({pendentes.length})</h2>
          <div className="flex flex-col gap-3">
            {pendentes.map((c) => (
              <CampoPendente
                key={`${estado?.url}-${c.id}-${c.situacao}`}
                campo={c}
                arquivos={arquivos}
                onEstado={setEstado}
                onErro={falhou}
              />
            ))}
          </div>
        </section>
      )}

      {conferir.length > 0 && (
        <section className="mb-6">
          <h2 className="m-0 mb-1 text-[17px]">Respondi por você: confira ({conferir.length})</h2>
          <p className="m-0 mb-3 text-[13px] text-neutral-400">
            Já está no site. Se algo não for verdade, corrija aqui e troque.
          </p>
          <div className="flex flex-col gap-3">
            {conferir.map((c) => (
              <CampoPendente
                key={`${estado?.url}-${c.id}-${c.situacao}`}
                campo={c}
                arquivos={arquivos}
                onEstado={setEstado}
                onErro={falhou}
              />
            ))}
          </div>
        </section>
      )}

      {prontos.length > 0 && (
        <section className="mb-6">
          <h2 className="m-0 mb-3 text-[17px]">Preenchidos ({prontos.length})</h2>
          <dl className="m-0 grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-x-4 gap-y-2 text-[13px]">
            {prontos.map((c) => (
              <div key={c.id} className="contents">
                <dt className="text-neutral-500">{c.rotulo || "Campo sem nome"}</dt>
                <dd className="m-0 line-clamp-3 break-words">{c.atual}</dd>
              </div>
            ))}
          </dl>
        </section>
      )}

      {vaga && (
        <section>
          <h2 className="m-0 mb-3 text-[17px]">A vaga</h2>
          {typeof analise.resumo === "string" && (
            <p className="m-0 mb-3 text-[14px] text-muted">{analise.resumo}</p>
          )}
          {lista(analise.stack).length > 0 && (
            <div className="mb-3 flex flex-wrap gap-1">
              {lista(analise.stack).map((t) => (
                <span key={t} className="tag tag-neutral">{t}</span>
              ))}
            </div>
          )}
          {lista(match.gaps).length > 0 && (
            <p className="m-0 mb-3 text-[13px] text-neutral-400">
              Não está no seu perfil: {lista(match.gaps).join(", ")}
            </p>
          )}
          {vaga.curriculo_json && (
            <iframe
              title="Currículo desta vaga"
              src={api.urlCurriculoPdf(vaga.id)}
              className="h-[520px] w-full rounded-[8px] border border-divider"
            />
          )}
        </section>
      )}
      {aviso && <Aviso texto={aviso.texto} erro={aviso.erro} onFechar={fechar} />}
    </div>
  );
}

export default function PaginaPreencher() {
  return (
    <Suspense>
      <Painel />
    </Suspense>
  );
}
