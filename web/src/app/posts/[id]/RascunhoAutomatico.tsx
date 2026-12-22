/** Gerar o corpo a partir da origem, e ver o que vai para o modelo. */

import type { PostDetalhe, SituacaoGeracao, TrechoFonte } from "@/lib/tipos";

import type { Form } from "./form";

export function RascunhoAutomatico({
  form,
  post,
  gerar,
  gerando,
  pendentes,
  fonte,
  gerarRascunho,
  verFonte,
}: {
  form: Form;
  post: PostDetalhe;
  gerar: SituacaoGeracao | null;
  gerando: "rascunho" | "linkedin" | null;
  pendentes: string[];
  fonte: TrechoFonte[] | null;
  gerarRascunho: (f: Form, p: PostDetalhe) => Promise<void>;
  verFonte: () => void;
}) {
  return (
    <div className="card flex flex-col gap-3">
      <div className="flex items-baseline gap-2">
        <span className="card-kicker">rascunho automático</span>
      </div>
      <p className="m-0 text-[12px] leading-[1.55] text-neutral-500">
        Lê a <strong>origem</strong>, escreve na voz de post, mede nas cinco camadas e
        devolve ao modelo o que faltou (até 3 voltas). Onde não houver fato, ele deixa{" "}
        <code>{"{{FALTA}}"}</code> em vez de inventar. O campo de notas privadas nunca
        vai.
      </p>
      {gerar && !gerar.disponivel ? (
        <p className="m-0 text-[12px] text-accent-300">Desligado: {gerar.motivo}.</p>
      ) : form.origem.length === 0 ? (
        <p className="m-0 text-[12px] text-accent-300">
          Preencha a origem (abaixo, no frontmatter) para ter matéria-prima.
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          className="btn btn-primary"
          disabled={gerando !== null || !gerar?.disponivel || form.origem.length === 0}
          onClick={() => void gerarRascunho(form, post)}
        >
          {gerando === "rascunho" ? "escrevendo… (~30 s)" : "gerar rascunho"}
        </button>
      </div>
      {pendentes.length > 0 && (
        <ul className="m-0 flex list-none flex-col gap-1 p-0 text-[11.5px] text-accent-300">
          {pendentes.map((x, i) => (
            <li key={i}>✗ {x}</li>
          ))}
        </ul>
      )}
      <details onToggle={(e) => (e.currentTarget.open ? verFonte() : undefined)}>
        <summary className="cursor-pointer text-[12px] text-muted">
          ver a matéria-prima (o que vai para o modelo)
        </summary>
        {fonte === null ? (
          <p className="m-0 mt-2 text-[12px] text-neutral-500">lendo…</p>
        ) : fonte.length === 0 ? (
          <p className="m-0 mt-2 text-[12px] text-neutral-500">sem origem ainda</p>
        ) : (
          fonte.map((t, i) => (
            <div key={i} className="mt-2">
              <div className="text-[11px] text-neutral-500">{t.rotulo}</div>
              <pre className="m-0 mt-1 max-h-[240px] overflow-auto whitespace-pre-wrap rounded-[8px] border border-divider p-2 font-mono text-[11px] leading-[1.5] text-muted">
                {t.texto}
              </pre>
            </div>
          ))
        )}
      </details>
    </div>
  );
}
