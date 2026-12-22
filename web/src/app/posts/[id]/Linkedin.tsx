/** O texto do LinkedIn: gerar, trocar a abertura, copiar e marcar como postado. */

import type { Abertura, PostDetalhe, SituacaoGeracao } from "@/lib/tipos";

import type { Form, Mudar } from "./form";

export function Linkedin({
  form,
  post,
  gerar,
  gerando,
  aberturas,
  motivoAbertura,
  mudar,
  gerarLinkedin,
  trocarAbertura,
  copiarLinkedin,
  marcarPostado,
}: {
  form: Form;
  post: PostDetalhe;
  gerar: SituacaoGeracao | null;
  gerando: "rascunho" | "linkedin" | null;
  aberturas: Abertura[];
  motivoAbertura: string;
  mudar: Mudar;
  gerarLinkedin: (f: Form, p: PostDetalhe) => Promise<void>;
  trocarAbertura: (texto: string, abertura: string) => void;
  copiarLinkedin: (texto: string) => Promise<void>;
  marcarPostado: () => Promise<void>;
}) {
  return (
    <div className="card flex flex-col gap-3">
      <div className="flex items-baseline gap-2">
        <span className="card-kicker">LinkedIn</span>
        {post.linkedin_postado_em && (
          <span className="ml-auto text-[11.5px] text-accent">postado ✓</span>
        )}
      </div>
      <p className="m-0 text-[12px] leading-[1.55] text-neutral-500">
        A cena, o número e o que você aprendeu — sem código, link no fim. O Copiloto não
        posta: você cola. A rotina é quarta ou quinta depois do post.
      </p>
      <textarea
        className="input min-h-[180px] resize-y text-[12.5px] leading-[1.6]"
        value={form.linkedin_texto}
        onChange={(e) => mudar("linkedin_texto", e.target.value)}
        placeholder="gere ou escreva aqui"
      />
      {aberturas.length > 0 && (
        <div className="flex flex-col gap-2">
          <span className="text-[12px] text-neutral-500">
            Aberturas — clique para trocar o primeiro parágrafo
          </span>
          {aberturas.map((a) => {
            const emUso = form.linkedin_texto.split(/\n\s*\n/)[0].trim() === a.texto;
            return (
              <button
                key={a.formula}
                type="button"
                className="flex cursor-pointer flex-col items-start gap-1 rounded-md border bg-transparent p-2 text-left"
                style={{ borderColor: emUso ? "var(--color-accent)" : "var(--color-divider)" }}
                aria-pressed={emUso}
                onClick={() => trocarAbertura(form.linkedin_texto, a.texto)}
              >
                <span className="text-[11px] text-neutral-500">
                  {a.nome}
                  {a.escolhida && " · recomendada"}
                  {emUso && " · em uso"}
                </span>
                <span className="text-[12.5px] leading-[1.5]">{a.texto}</span>
              </button>
            );
          })}
          {motivoAbertura && (
            <p className="m-0 text-[12px] leading-[1.55] text-neutral-500">
              Por que a recomendada: {motivoAbertura}
            </p>
          )}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <span className="tnum text-[11px] text-neutral-500">
          {form.linkedin_texto.split(/\s+/).filter(Boolean).length}/220 palavras
        </span>
        <label className="ml-auto flex items-center gap-2 text-[12px] text-neutral-500">
          postar em
          <input
            type="date"
            className="input py-[3px] text-[12px]"
            value={form.linkedin_em}
            onChange={(e) => mudar("linkedin_em", e.target.value)}
          />
        </label>
      </div>
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          className="btn btn-secondary"
          disabled={gerando !== null || !gerar?.disponivel}
          title={gerar?.disponivel ? "" : (gerar?.motivo ?? "")}
          onClick={() => void gerarLinkedin(form, post)}
        >
          {gerando === "linkedin" ? "gerando…" : form.linkedin_texto ? "gerar de novo" : "gerar"}
        </button>
        <button
          type="button"
          className="btn btn-secondary"
          disabled={!form.linkedin_texto.trim()}
          onClick={() => void copiarLinkedin(form.linkedin_texto)}
        >
          copiar
        </button>
        {post.estado === "publicado" && !post.linkedin_postado_em && (
          <button
            type="button"
            className="btn btn-primary"
            disabled={!form.linkedin_texto.trim()}
            onClick={() => void marcarPostado()}
          >
            postei
          </button>
        )}
      </div>
    </div>
  );
}
