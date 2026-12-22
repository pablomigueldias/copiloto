"use client";

import { useEffect, useState } from "react";

import { quando } from "@/components/ui";
import { api } from "@/lib/api";
import type {
  FatoFicha,
  FichaDados,
  LeadDetalhe,
  RascunhoCrm,
} from "@/lib/tipos";

// O Pesquisador e o Redator de um negócio: a ficha com fonte, e o e-mail 1 e
// o lembrete como rascunho, revisado aqui mesmo. Moram aqui porque aparecem em dois
// lugares: na página completa do lead e na ficha lateral do CRM.

/** "27/09, 14:05": a linha do tempo é passado, e com hora. */
export function dataHora(iso: string): string {
  return new Intl.DateTimeFormat("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(iso));
}

export function Fonte({ url }: { url: string }) {
  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      className="ml-2 text-[11.5px] text-neutral-500 hover:text-accent"
    >
      fonte ↗
    </a>
  );
}

function Fato({
  rotulo,
  fato,
  formato,
}: {
  rotulo: string;
  fato: FatoFicha | null;
  formato?: (v: FatoFicha["valor"]) => string;
}) {
  return (
    <div className="flex flex-col gap-[2px] border-t border-divider py-[9px] first:border-t-0">
      <span className="card-kicker text-neutral-500">{rotulo}</span>
      {fato ? (
        <span className="text-[14px] text-text">
          {formato ? formato(fato.valor) : String(fato.valor)}
          <Fonte url={fato.fonte} />
        </span>
      ) : (
        <span className="text-[13.5px] text-neutral-500">
          não achei no site
        </span>
      )}
    </div>
  );
}

const PAROU: Record<string, string> = {
  completo: "parou porque achou tudo",
  teto: "parou no teto de páginas sem achar tudo",
  "acabaram as páginas": "leu o site inteiro",
};

export function Ficha({ d }: { d: FichaDados }) {
  const js = d.com_javascript?.length ?? 0;
  return (
    <div className="card">
      <div className="mb-2 flex items-baseline gap-2">
        <h2 className="m-0 text-[17px]">Ficha</h2>
        <span className="text-[12px] text-neutral-500">
          {d.paginas.length} página(s) lida(s) de {d.site}
          {d.parou_porque && PAROU[d.parou_porque]
            ? ` · ${PAROU[d.parou_porque]}`
            : ""}
          {js ? ` · ${js} com JavaScript` : ""}
        </span>
      </div>
      <Fato rotulo="O que a clínica faz" fato={d.o_que_faz} />
      <Fato rotulo="Gancho para o e-mail" fato={d.gancho} />
      <Fato rotulo="Psicólogos com CRP no site" fato={d.psicologos_crp} />
      <Fato
        rotulo="Agendamento online"
        fato={d.agendamento_online}
        formato={(v) => `sim (“${v}”)`}
      />
      <Fato
        rotulo="WhatsApp publicado"
        fato={d.whatsapp}
        formato={(v) => `sim: ${v}`}
      />
      <div className="flex flex-col gap-[2px] border-t border-divider py-[9px]">
        <span className="card-kicker text-neutral-500">E-mails publicados</span>
        {d.emails.length ? (
          d.emails.map((e) => (
            <span key={String(e.valor)} className="text-[14px] text-text">
              {String(e.valor)}
              <Fonte url={e.fonte} />
            </span>
          ))
        ) : (
          <span className="text-[13.5px] text-neutral-500">nenhum</span>
        )}
      </div>
    </div>
  );
}

type Tipo = RascunhoCrm["tipo"];
const NOME: Record<Tipo, string> = {
  email_frio: "o e-mail 1",
  lembrete_frio: "o lembrete",
};

/** O texto que eu reviso, copio para o webmail e marco como enviado. */
function RascunhoEmail({
  r,
  para,
  ocupado,
  onSalvar,
  onDescartar,
  onEnviei,
  onCopiado,
}: {
  r: RascunhoCrm;
  para: string | null;
  ocupado: boolean;
  onSalvar: (texto: string) => void;
  onDescartar: () => void;
  onEnviei: () => void;
  onCopiado: (o_que: string) => void;
}) {
  const original = `Assunto: ${r.assunto}\n\n${r.corpo}`;
  const [texto, setTexto] = useState(original);
  const mudou = texto.trim() !== original.trim();
  const copiar = (t: string, o_que: string) =>
    navigator.clipboard.writeText(t).then(() => onCopiado(o_que));
  return (
    <div className="flex flex-col gap-2">
      <div className="text-[12.5px] text-neutral-500">
        Revise, copie para o webmail do comercial@, envie e marque aqui.
      </div>
      <div className="text-[13px]">
        <span className="card-kicker text-neutral-500">para </span>
        {para}
      </div>
      <textarea
        className="input min-h-[260px] font-sans text-[13px] leading-[1.6]"
        value={texto}
        onChange={(e) => setTexto(e.target.value)}
        aria-label="rascunho do e-mail"
      />
      {r.avisos.map((a) => (
        <div key={a} className="text-[12.5px] text-accent-300">
          ⚠ {a}
        </div>
      ))}
      {r.problemas.map((p) => (
        <div key={p} className="text-[12.5px] text-accent-300">
          ⚠ depois da sua edição: {p}
        </div>
      ))}
      <div className="flex flex-wrap gap-2">
        {mudou ? (
          <>
            <button
              type="button"
              className="btn btn-primary"
              disabled={ocupado}
              onClick={() => onSalvar(texto)}
            >
              {ocupado ? "…" : "Salvar edição"}
            </button>
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() => setTexto(original)}
            >
              desfazer
            </button>
          </>
        ) : (
          <>
            {para && (
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => copiar(para, "Endereço copiado")}
              >
                copiar endereço
              </button>
            )}
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() => copiar(r.assunto, "Assunto copiado")}
            >
              copiar assunto
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => copiar(r.corpo, "Texto copiado")}
            >
              copiar texto
            </button>
            <button
              type="button"
              className="btn btn-primary"
              disabled={ocupado}
              onClick={onEnviei}
            >
              {ocupado ? "…" : "Enviei"}
            </button>
            <button
              type="button"
              className="btn btn-ghost"
              disabled={ocupado}
              onClick={onDescartar}
            >
              descartar
            </button>
          </>
        )}
      </div>
    </div>
  );
}

export function CartaoEmail({
  lead,
  onLead,
  ok,
  falhou,
}: {
  lead: LeadDetalhe;
  onLead: (l: LeadDetalhe) => void;
  ok: (t: string) => void;
  falhou: (t: string, e?: unknown) => void;
}) {
  const [ocupado, setOcupado] = useState(false);
  const enviado = (tipo: Tipo) =>
    lead.interacoes.find((i) => i.tipo === tipo && i.direcao === "saida") ??
    null;
  const emailEnviado = enviado("email_frio");
  const lembreteEnviado = enviado("lembrete_frio");
  const prazoLembrete = lead.tarefas.find(
    (t) => t.tipo === "lembrete" && !t.feita_em,
  )?.vence_em;

  const rodar = async (acao: () => Promise<void>, erro: string) => {
    setOcupado(true);
    try {
      await acao();
    } catch (e) {
      falhou(erro, e);
    } finally {
      setOcupado(false);
    }
  };
  const escrever = (tipo: Tipo) =>
    rodar(async () => {
      const r = await api.escreverLead(lead.id, tipo);
      onLead(r.lead);
      ok(
        r.avisos.length
          ? `Rascunho pronto, com aviso: ${r.avisos.join("; ")}`
          : `Rascunho d${NOME[tipo]} pronto para revisar`,
      );
    }, `Não escrevi ${NOME[tipo]}`);

  // Uma etapa por vez: o e-mail 1 até sair, depois o lembrete, depois nada.
  const etapa: Tipo = emailEnviado ? "lembrete_frio" : "email_frio";
  const vivo = lead.rascunhos.find((r) => r.tipo === etapa) ?? null;

  let corpo: React.ReactNode;
  if (lembreteEnviado) {
    corpo = (
      <p className="m-0 text-[13.5px] text-muted">
        Lembrete enviado em {dataHora(lembreteEnviado.criado_em)}. Depois
        dele, nada: se não responderem, o lead encerra.
      </p>
    );
  } else if (vivo) {
    corpo = (
      <RascunhoEmail
        // Versão nova do servidor (salvei, ou outra aba) remonta o editor.
        key={`${vivo.id}:${vivo.assunto}:${vivo.corpo}`}
        r={vivo}
        para={lead.email}
        ocupado={ocupado}
        onSalvar={(texto) =>
          rodar(async () => {
            onLead(await api.editarRascunho(lead.id, vivo.id, texto));
            ok("Edição salva");
          }, "Não salvei a edição")
        }
        onDescartar={() =>
          rodar(async () => {
            onLead(await api.descartarRascunho(lead.id, vivo.id));
            ok("Rascunho descartado");
          }, "Não descartei o rascunho")
        }
        onEnviei={() =>
          rodar(async () => {
            onLead(await api.envieiLead(lead.id, vivo.id));
            ok(`${NOME[vivo.tipo]} marcado como enviado`);
          }, "Não consegui marcar o envio")
        }
        onCopiado={ok}
      />
    );
  } else {
    corpo = (
      <div className="flex flex-col gap-2">
        {emailEnviado && (
          <p className="m-0 text-[13.5px] text-muted">
            E-mail 1 enviado em {dataHora(emailEnviado.criado_em)}.
            {prazoLembrete &&
              ` Sem resposta, o lembrete pode sair a partir de ${quando(prazoLembrete)}.`}
          </p>
        )}
        <div>
          <button
            type="button"
            className="btn btn-primary"
            disabled={ocupado || !lead.email_confirmado}
            onClick={() => escrever(etapa)}
          >
            {ocupado ? "escrevendo…" : `Escrever ${NOME[etapa]}`}
          </button>
        </div>
        {!lead.email_confirmado && (
          <span className="text-[12.5px] text-neutral-500">
            Só depois que o Pesquisador confirmar o e-mail no site da clínica.
          </span>
        )}
      </div>
    );
  }

  return (
    <div className="card">
      <h2 className="m-0 mb-3 text-[17px]">E-mail</h2>
      {corpo}
    </div>
  );
}

/** Ler o site da clínica e montar a ficha. Sem endereço, usa o do lead. */
export function Pesquisar({
  lead,
  onLead,
  ok,
  falhou,
  compacto = false,
}: {
  lead: LeadDetalhe;
  onLead: (l: LeadDetalhe) => void;
  ok: (t: string) => void;
  falhou: (t: string, e?: unknown) => void;
  compacto?: boolean;
}) {
  const [site, setSite] = useState("");
  const [pesquisando, setPesquisando] = useState(false);
  const jaTem = lead.interacoes.some((i) => i.tipo === "ficha");

  const pesquisar = async () => {
    setPesquisando(true);
    try {
      const r = await api.pesquisarLead(lead.id, site.trim() || undefined);
      onLead(r.lead);
      if (r.status === "ok")
        ok(
          r.email_confirmado
            ? "Ficha pronta: e-mail confirmado no site"
            : "Ficha pronta, mas nenhum e-mail confirmado no site",
        );
      else falhou(r.mensagem);
    } catch (e) {
      falhou("A pesquisa falhou", e);
    } finally {
      setPesquisando(false);
    }
  };

  return (
    <div className={compacto ? "" : "card"}>
      {!compacto && (
        <>
          <h2 className="m-0 mb-3 text-[17px]">Pesquisar</h2>
          <p className="m-0 mb-3 text-[13.5px] text-muted">
            Lê o site público da clínica página por página (contato, equipe e
            agendamento primeiro) e para assim que acha e-mail, WhatsApp,
            agendamento e equipe, ou em 15 páginas. Página montada por
            JavaScript é aberta num navegador. Respeita o robots.txt. Sem
            endereço, usa o domínio do e-mail, se não for de provedor gratuito.
          </p>
        </>
      )}
      <div className="flex flex-wrap gap-2">
        <input
          className="input min-w-[200px] flex-1"
          placeholder={
            lead.site ?? "site da clínica (ex.: clinicaaurora.com.br)"
          }
          value={site}
          onChange={(e) => setSite(e.target.value)}
          aria-label="site da clínica"
        />
        <button
          type="button"
          className="btn btn-primary"
          disabled={pesquisando}
          onClick={pesquisar}
        >
          {pesquisando
            ? "lendo o site…"
            : jaTem
              ? "Pesquisar de novo"
              : "Pesquisar"}
        </button>
      </div>
      {pesquisando && (
        <p className="m-0 mt-2 text-[12.5px] text-neutral-500">
          Pode levar até um minuto: o Pesquisador abre página por página.
        </p>
      )}
    </div>
  );
}

/**
 * O Pesquisador e o Redator dentro da ficha lateral do negócio: pesquisar,
 * escrever, marcar "enviei" e ver a ficha, sem sair do kanban.
 */
export function ProspeccaoNegocio({
  id,
  onMudou,
  ok,
  falhou,
}: {
  id: number;
  onMudou: () => void;
  ok: (t: string) => void;
  falhou: (t: string, e?: unknown) => void;
}) {
  const [lead, setLead] = useState<LeadDetalhe | null>(null);
  const [erro, setErro] = useState<string | null>(null);

  useEffect(() => {
    api
      .lead(id)
      .then(setLead)
      .catch((e) => setErro((e as Error).message));
  }, [id]);

  const mudou = (l: LeadDetalhe) => {
    setLead(l);
    onMudou();
  };

  if (erro) return <p className="m-0 text-[13px] text-[#e07f86]">{erro}</p>;
  if (!lead)
    return <div className="h-24 animate-pulse rounded-[10px] bg-surface" />;
  const ficha = lead.interacoes.find((i) => i.tipo === "ficha")?.dados ?? null;

  return (
    <div className="flex flex-col gap-3">
      <div className="text-[13.5px]">
        <span className="text-neutral-500">envio para </span>
        {lead.email ?? <span className="text-neutral-500">sem e-mail</span>}
        {lead.email && (
          <span
            className={`ml-2 text-[12px] ${lead.email_confirmado ? "text-accent" : "text-accent-300"}`}
          >
            {lead.email_confirmado
              ? "confirmado no site"
              : "não confirmado: não enviar"}
          </span>
        )}
        {lead.email_fonte && <Fonte url={lead.email_fonte} />}
        {lead.pesquisado_em && (
          <span className="ml-2 text-[12px] text-neutral-500">
            · pesquisado em {dataHora(lead.pesquisado_em)}
          </span>
        )}
      </div>
      <Pesquisar lead={lead} onLead={mudou} ok={ok} falhou={falhou} compacto />
      <CartaoEmail lead={lead} onLead={mudou} ok={ok} falhou={falhou} />
      {ficha && (
        <details open className="group">
          <summary className="cursor-pointer text-[12.5px] text-neutral-400 hover:text-text">
            ficha do Pesquisador
          </summary>
          <div className="mt-2">
            <Ficha d={ficha} />
          </div>
        </details>
      )}
    </div>
  );
}
