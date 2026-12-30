"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";

import { Aviso } from "@/components/Dialogo";
import { Cabecalho, Erro, Numero, Vazio } from "@/components/ui";
import { api } from "@/lib/api";
import { useAvisos } from "@/lib/avisos";
import {
  ROTULO_STATUS as ROTULO,
  STATUS_VAGA,
  type Demanda,
  type EmailSituacao,
  type MensagemVaga,
  type Metricas,
  type PedidoDaVaga,
  type VagaLinha,
} from "@/lib/tipos";

import { GavetaVaga } from "./GavetaVaga";

function ColarVaga({
  onCriada,
  onErro,
}: {
  onCriada: (id: string, analisar: boolean) => void;
  onErro: (msg: string, e: unknown) => void;
}) {
  const [aberto, setAberto] = useState(false);
  const [descricao, setDescricao] = useState("");
  const [titulo, setTitulo] = useState("");
  const [empresa, setEmpresa] = useState("");
  const [link, setLink] = useState("");
  const [fonte, setFonte] = useState("");
  const [enviando, setEnviando] = useState<"salvar" | "analisar" | null>(null);

  const faltam = Math.max(0, 50 - descricao.trim().length);
  const curta = faltam > 0;

  const salvar = async (analisar: boolean) => {
    setEnviando(analisar ? "analisar" : "salvar");
    try {
      const v = await api.colarVaga({
        descricao: descricao.trim(),
        // Nulo é diferente de vazio: nulo deixa o extrator preencher. O título
        // sai da primeira linha da descrição e o e-mail de contato sai por
        // regex do corpo — preencher à mão só quando o anúncio engana.
        titulo: titulo.trim() || null,
        empresa: empresa.trim() || null,
        link: link.trim() || null,
        fonte: fonte.trim() || null,
      });
      setDescricao("");
      setTitulo("");
      setEmpresa("");
      setLink("");
      setFonte("");
      setAberto(false);
      onCriada(v.id, analisar);
    } catch (e) {
      onErro("Não consegui salvar a vaga", e);
    } finally {
      setEnviando(null);
    }
  };

  if (!aberto)
    return (
      <button
        type="button"
        onClick={() => setAberto(true)}
        className="btn btn-primary"
      >
        Colar uma vaga
      </button>
    );

  const rotulo = "card-kicker mb-[5px] block text-neutral-400";

  return (
    <div className="card elev-sm w-[min(560px,100%)]">
      <div className="mb-3 flex items-baseline gap-3">
        <h3 className="m-0 text-[16px]">Colar uma vaga</h3>
        <button
          type="button"
          onClick={() => setAberto(false)}
          className="btn btn-ghost ml-auto px-2 py-1 text-[12.5px]"
        >
          fechar
        </button>
      </div>

      <label className={rotulo} htmlFor="nova-descricao">
        Descrição — cole o anúncio inteiro
      </label>
      <textarea
        id="nova-descricao"
        className="input mb-1 min-h-[170px] resize-y text-[13.5px]"
        value={descricao}
        autoFocus
        onChange={(e) => setDescricao(e.target.value)}
        placeholder="O texto do anúncio, como veio. É daqui que saem os requisitos, a senioridade e o cruzamento com o Perfil Mestre."
      />
      <p className="m-0 mb-3 text-[12px] text-neutral-500">
        {curta
          ? `faltam ${faltam} caracteres — abaixo de 50 não dá para extrair requisitos`
          : `${descricao.trim().length} caracteres`}
      </p>

      <div className="mb-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div>
          <label className={rotulo} htmlFor="nova-titulo">
            Título
          </label>
          <input
            id="nova-titulo"
            className="input"
            value={titulo}
            onChange={(e) => setTitulo(e.target.value)}
            placeholder="sai da descrição se vazio"
          />
        </div>
        <div>
          <label className={rotulo} htmlFor="nova-empresa">
            Empresa
          </label>
          <input
            id="nova-empresa"
            className="input"
            value={empresa}
            onChange={(e) => setEmpresa(e.target.value)}
          />
        </div>
        <div>
          <label className={rotulo} htmlFor="nova-link">
            Link do anúncio
          </label>
          <input
            id="nova-link"
            className="input"
            value={link}
            onChange={(e) => setLink(e.target.value)}
            placeholder="https://…"
          />
        </div>
        <div>
          <label className={rotulo} htmlFor="nova-fonte">
            Onde eu vi
          </label>
          <input
            id="nova-fonte"
            className="input"
            value={fonte}
            onChange={(e) => setFonte(e.target.value)}
            placeholder="LinkedIn, indicação, Gupy…"
          />
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          disabled={enviando !== null || curta}
          onClick={() => salvar(true)}
          className="btn btn-primary"
        >
          {enviando === "analisar" ? "salvando…" : "salvar e analisar"}
        </button>
        <button
          type="button"
          disabled={enviando !== null || curta}
          onClick={() => salvar(false)}
          className="btn btn-secondary"
        >
          {enviando === "salvar" ? "salvando…" : "só salvar"}
        </button>
        <span className="text-[12px] text-neutral-500">
          Analisar chama o extrator e o cruzamento — leva alguns segundos.
        </span>
      </div>
    </div>
  );
}

/** Resposta que chegou no e-mail e o Copiloto não soube de qual vaga é. */
function SemVaga({
  mensagens,
  vagas,
  onEscolher,
}: {
  mensagens: MensagemVaga[];
  vagas: VagaLinha[];
  onEscolher: (mensagem: string, vaga: string | null) => Promise<void>;
}) {
  const [ocupada, setOcupada] = useState<string | null>(null);
  const escolher = async (m: string, v: string | null) => {
    setOcupada(m);
    await onEscolher(m, v);
    setOcupada(null);
  };
  return (
    <section className="mb-8">
      <h2 className="m-0 mb-3 text-[19px]">De qual vaga é este e-mail?</h2>
      <ul className="m-0 flex list-none flex-col gap-3 p-0">
        {mensagens.map((m) => (
          <li key={m.id} className="card">
            <div className="text-[14px] [overflow-wrap:anywhere]">
              {m.assunto || "(sem assunto)"}
            </div>
            <div className="text-[12px] text-neutral-500 [overflow-wrap:anywhere]">
              {m.remetente}
            </div>
            <p className="m-0 line-clamp-2 text-[13px] text-muted">{m.texto}</p>
            <div className="flex flex-wrap gap-2">
              <select
                className="input max-w-[300px]"
                aria-label={`Vaga do e-mail ${m.assunto ?? ""}`}
                value=""
                disabled={ocupada !== null}
                onChange={(e) => void escolher(m.id, e.target.value)}
              >
                <option value="" disabled>
                  {ocupada === m.id ? "lendo…" : "escolher a vaga"}
                </option>
                {vagas.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.titulo}
                    {v.empresa ? ` — ${v.empresa}` : ""}
                  </option>
                ))}
              </select>
              <button
                type="button"
                className="btn btn-ghost"
                disabled={ocupada !== null}
                onClick={() => void escolher(m.id, null)}
              >
                não é de candidatura
              </button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

const PEDIDOS_A_VISTA = 12;

function Pedidos({
  titulo,
  ajuda,
  itens,
  marcar = false,
  detalhe,
}: {
  titulo: string;
  ajuda: string;
  itens?: PedidoDaVaga[];
  marcar?: boolean;
  detalhe?: (p: PedidoDaVaga) => string;
}) {
  const linha = (p: PedidoDaVaga) => {
    const extra = detalhe?.(p);
    return (
      <li key={p.nome} className="text-[13.5px]">
        <div className="flex items-baseline justify-between gap-3">
          <span className={marcar && !p.tenho ? "text-text" : "text-muted"}>
            {p.nome}
            {marcar && p.tenho && (
              <span className="ml-[6px] text-accent-300" role="img" aria-label="você tem">
                ✓
              </span>
            )}
          </span>
          <span className="tnum flex-none text-neutral-500" title={`${p.das_vagas}% das vagas`}>
            {p.vezes}
          </span>
        </div>
        {extra && (
          <div className="line-clamp-2 text-[12px] text-neutral-500" title={extra}>
            {extra}
          </div>
        )}
      </li>
    );
  };
  const lista = "m-0 flex list-none flex-col gap-2 p-0";
  const resto = itens?.slice(PEDIDOS_A_VISTA) ?? [];

  return (
    <section>
      <h2 className="m-0 mb-1 text-[19px]">{titulo}</h2>
      {itens?.length ? (
        <>
          <p className="m-0 mb-4 text-[12.5px] text-neutral-500">{ajuda}</p>
          <ul className={lista}>{itens.slice(0, PEDIDOS_A_VISTA).map(linha)}</ul>
          {resto.length > 0 && (
            <details className="mt-2">
              <summary className="cursor-pointer text-[12.5px] text-neutral-400">
                mais {resto.length}
              </summary>
              <ul className={`${lista} mt-2`}>{resto.map(linha)}</ul>
            </details>
          )}
        </>
      ) : (
        <p className="m-0 text-[13.5px] text-neutral-500">
          {itens ? "Nada aqui por enquanto. A lista sai das vagas analisadas." : "carregando…"}
        </p>
      )}
    </section>
  );
}

export default function Candidaturas() {
  const [vagas, setVagas] = useState<VagaLinha[] | null>(null);
  const [metricas, setMetricas] = useState<Metricas | null>(null);
  const [demanda, setDemanda] = useState<Demanda | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [busca, setBusca] = useState("");
  const [filtro, setFiltro] = useState<string>("");
  const [aberta, setAberta] = useState<string | null>(null);
  const [analisando, setAnalisando] = useState<string | null>(null);
  const [soltas, setSoltas] = useState<MensagemVaga[]>([]);
  const [email, setEmail] = useState<EmailSituacao | null>(null);
  const [lendo, setLendo] = useState(false);
  const { aviso, ok, falhou, fechar } = useAvisos();

  const carregar = useCallback(
    (): Promise<void> =>
      Promise.all([
        api.vagas({ limite: 200 }),
        api.metricasVagas(),
        api.mensagensSemVaga(),
        api.demandaVagas(),
      ])
        .then(([v, m, s, d]) => {
          setVagas(v.itens);
          setMetricas(m);
          setSoltas(s);
          setDemanda(d);
        })
        .catch((e: Error) => setErro(String(e.message ?? e))),
    [],
  );

  const lerEmail = useCallback(
    async (avisar: boolean) => {
      setLendo(true);
      try {
        const e = await api.lerEmail();
        setEmail(e);
        if (e.novas) {
          ok(
            e.novas === 1
              ? "1 resposta nova no e-mail"
              : `${e.novas} respostas novas no e-mail`,
          );
          await carregar();
        } else if (avisar) ok("Nenhuma resposta nova no e-mail");
      } catch (e) {
        falhou("Não consegui ler o e-mail", e);
      } finally {
        setLendo(false);
      }
    },
    [carregar, ok, falhou],
  );

  // A lista aparece na hora; o e-mail é lido em seguida e atualiza o que mudou.
  useEffect(() => {
    void carregar();
    api
      .situacaoEmail()
      .then((e) => {
        setEmail(e);
        if (e.configurado) void lerEmail(false);
      })
      .catch(() => {});
  }, [carregar, lerEmail]);

  const filtradas = useMemo(() => {
    if (!vagas) return null;
    const alvo = busca.trim().toLowerCase();
    return vagas.filter(
      (v) =>
        (!filtro || v.status === filtro) &&
        (!alvo ||
          v.titulo.toLowerCase().includes(alvo) ||
          (v.empresa ?? "").toLowerCase().includes(alvo)),
    )
      // O que depende de mim primeiro; encerrada por último.
      .sort(
        (a, b) =>
          Number(a.status === "fim") - Number(b.status === "fim") ||
          Number(b.proximo?.hoje ?? false) - Number(a.proximo?.hoje ?? false),
      );
  }, [vagas, busca, filtro]);

  return (
    <div className="max-w-[1180px] px-[clamp(24px,4vw,56px)] pb-14 pt-[34px]">
      <Cabecalho>Candidaturas</Cabecalho>
      <h1 className="m-0 mb-3 text-[clamp(32px,3.6vw,42px)]">
        Minhas candidaturas
      </h1>
      <p className="m-0 mb-7 max-w-[62ch] text-[15px] text-muted">
        Em que etapa cada uma está e o que você precisa fazer agora. Quem
        depende de você aparece primeiro.
      </p>
      <div className="mb-7 flex flex-wrap items-center gap-3">
        <Link href="/candidaturas/linkedin" className="btn btn-secondary">
          Nota do meu LinkedIn
        </Link>
        <Link href="/candidaturas/plataformas" className="btn btn-secondary">
          Plataformas
        </Link>
        {email?.configurado ? (
          <>
            <button
              type="button"
              className="btn btn-secondary"
              disabled={lendo}
              onClick={() => void lerEmail(true)}
            >
              {lendo ? "lendo e-mail…" : "Ler e-mail agora"}
            </button>
            <span className="text-[12.5px] text-neutral-500 [overflow-wrap:anywhere]">
              Respostas em {email.usuario} entram sozinhas.
            </span>
          </>
        ) : email ? (
          <span className="text-[12.5px] text-neutral-500">
            E-mail ainda não conectado: registre as respostas abrindo a vaga.
          </span>
        ) : null}
      </div>

      {erro && <Erro>{erro}</Erro>}

      <div className="mb-8 flex flex-wrap gap-[38px]">
        <Numero
          valor={metricas?.para_fazer ?? 0}
          rotulo="Esperando você"
          cor="text-accent-300"
        />
        <Numero valor={vagas?.length ?? 0} rotulo="Vagas" />
        <Numero
          valor={
            metricas?.taxa_resposta != null
              ? `${Math.round(metricas.taxa_resposta)}%`
              : "—"
          }
          rotulo="Taxa de resposta"
        />
        <Numero
          valor={
            metricas?.dias_ate_resposta != null
              ? metricas.dias_ate_resposta.toFixed(1)
              : "—"
          }
          rotulo="Dias até responder"
        />
        <Numero
          valor={
            metricas?.score_medio != null
              ? Math.round(metricas.score_medio)
              : "—"
          }
          rotulo="Aderência média"
        />
      </div>

      {soltas.length > 0 && (
        <SemVaga
          mensagens={soltas}
          vagas={vagas ?? []}
          onEscolher={async (m, v) => {
            try {
              await api.vincularMensagem(m, v);
              ok(v ? "E-mail registrado na vaga" : "E-mail descartado");
            } catch (e) {
              falhou("Não consegui registrar", e);
            }
            await carregar();
          }}
        />
      )}

      <div className="mb-5 flex flex-wrap items-start gap-3">
        <input
          className="input max-w-[260px]"
          type="search"
          placeholder="Buscar vaga ou empresa"
          value={busca}
          onChange={(e) => setBusca(e.target.value)}
        />
        <div className="flex flex-wrap gap-1 rounded-[8px] border border-divider p-[3px]">
          <button
            type="button"
            onClick={() => setFiltro("")}
            className={`rounded-[6px] px-[10px] py-[5px] text-[12.5px] ${
              filtro === ""
                ? "bg-[color-mix(in_srgb,var(--color-accent)_14%,transparent)] text-accent-200"
                : "text-neutral-400 hover:text-text"
            }`}
          >
            todas
          </button>
          {STATUS_VAGA.map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => setFiltro(s)}
              className={`rounded-[6px] px-[10px] py-[5px] text-[12.5px] ${
                filtro === s
                  ? "bg-[color-mix(in_srgb,var(--color-accent)_14%,transparent)] text-accent-200"
                  : "text-neutral-400 hover:text-text"
              }`}
            >
              {ROTULO[s]}
              {metricas?.por_status?.[s] ? (
                <span className="tnum ml-[6px] text-neutral-500">
                  {metricas.por_status[s]}
                </span>
              ) : null}
            </button>
          ))}
        </div>
        <div className="ml-auto w-full max-w-[560px] sm:w-auto">
          <ColarVaga
            onErro={falhou}
            onCriada={async (id, analisar) => {
              setAberta(id);
              if (!analisar) {
                ok("Vaga salva — analise quando quiser");
                void carregar();
                return;
              }
              ok("Vaga salva — extraindo os requisitos…");
              setAnalisando(id);
              try {
                await api.analisarVaga(id);
                ok("Requisitos extraídos e aderência calculada");
              } catch (e) {
                falhou("Salvei, mas a análise falhou", e);
              }
              setAnalisando(null);
              void carregar();
            }}
          />
        </div>
      </div>

      <div className="grid grid-cols-1 items-start gap-[clamp(28px,4vw,56px)] lg:grid-cols-[minmax(0,7fr)_minmax(240px,3fr)]">
        <section>
          {!vagas && <p className="text-[13px] text-neutral-500">carregando…</p>}
          {vagas?.length === 0 && (
            <Vazio titulo="Nenhuma vaga ainda">
              Cole uma descrição de vaga para o agente extrair os requisitos,
              cruzar com o Perfil Mestre e escrever um currículo adaptado.
            </Vazio>
          )}

          {filtradas && filtradas.length > 0 && (
            <div className="overflow-x-auto">
              <table className="table min-w-[680px]">
                <thead>
                  <tr>
                    <th>Vaga</th>
                    <th className="w-[150px]">Etapa</th>
                    <th>Próximo passo</th>
                    <th className="w-[80px]">Aderência</th>
                  </tr>
                </thead>
                <tbody>
                  {filtradas.map((v) => (
                    <tr
                      key={v.id}
                      onClick={() => setAberta(v.id)}
                      className="cursor-pointer hover:bg-[color-mix(in_srgb,var(--color-text)_4%,transparent)]"
                    >
                      <td>
                        <button
                          type="button"
                          className="cursor-pointer border-0 bg-transparent p-0 text-left text-[14px] text-text"
                        >
                          {v.titulo}
                        </button>
                        <div className="text-[12px] text-neutral-500">
                          {[v.empresa, v.senioridade, v.localizacao]
                            .filter(Boolean)
                            .join(" · ") || "—"}
                        </div>
                      </td>
                      <td>
                        <span className="tag tag-neutral">
                          {ROTULO[v.status] ?? v.status}
                        </span>
                      </td>
                      <td className="text-[13px]">
                        {v.proximo?.hoje && (
                          <span className="mr-2 inline-block h-[7px] w-[7px] rounded-full bg-accent" />
                        )}
                        <span className={v.proximo?.hoje ? "" : "text-neutral-500"}>
                          {v.proximo?.texto}
                        </span>
                      </td>
                      <td className="tnum text-[13px] text-accent-300">
                        {v.match_score ?? "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <div className="flex flex-col gap-9">
          <Pedidos
            titulo="O que o mercado pediu"
            ajuda={`Em quantas das ${demanda?.vagas ?? 0} vagas analisadas cada assunto aparece. ✓ é o que você já tem.`}
            itens={demanda?.mercado}
            marcar
          />
          <Pedidos
            titulo="Projetos que as vagas pediram"
            ajuda="Que tipo de projeto prova o que elas pedem, e qual dos seus já serve."
            itens={demanda?.projetos}
            marcar
            detalhe={(p) =>
              p.tenho ? `você tem: ${p.detalhes.join(", ")}` : "nenhum projeto seu ainda"
            }
          />
          <Pedidos
            titulo="Conhecimentos que faltam"
            ajuda="O que as vagas pediram e não está no seu perfil nem nos seus estudos."
            itens={demanda?.faltam}
            detalhe={(p) => p.detalhes.filter((d) => d !== p.nome).join(" · ")}
          />
        </div>
      </div>

      {aberta && (
        <GavetaVaga
          key={`${aberta}-${analisando === aberta}`}
          vagaId={aberta}
          analisando={analisando === aberta}
          onFechar={() => setAberta(null)}
          onMudou={() => void carregar()}
          onOk={ok}
          onErro={falhou}
        />
      )}

      {aviso && <Aviso texto={aviso.texto} erro={aviso.erro} onFechar={fechar} />}
    </div>
  );
}
