/** Os campos que viram o cabeçalho do .mdx. */

import type { PostDetalhe, VocabularioBlog } from "@/lib/tipos";

import type { Form, Mudar } from "./form";

function Contador({ n, min, max }: { n: number; min: number; max: number }) {
  const ok = n >= min && n <= max;
  return (
    <span className={`tnum text-[11px] ${ok ? "text-neutral-500" : "text-accent-300"}`}>
      {n}/{max}
      {n < min ? ` (mín. ${min})` : ""}
    </span>
  );
}

export function Frontmatter({
  form,
  post,
  vocab,
  mudar,
}: {
  form: Form;
  post: PostDetalhe;
  vocab: VocabularioBlog | null;
  mudar: Mudar;
}) {
  const d = post.diagnostico;
  return (
    <div className="card flex flex-col gap-3">
      <span className="card-kicker">frontmatter</span>

      <label className="flex flex-col gap-1 text-[12px] text-neutral-500">
        slug (nome do arquivo e URL)
        {/* No ar, o endereço não muda: o link compartilhado quebraria. */}
        <input
          className="input font-mono text-[12.5px] disabled:opacity-60"
          disabled={post.estado === "publicado"}
          title={post.estado === "publicado" ? "post no ar: o endereço não muda" : ""}
          value={form.slug}
          onChange={(e) => mudar("slug", e.target.value)}
          placeholder="rag-que-diz-nao-sei"
        />
      </label>

      <label className="flex flex-col gap-1 text-[12px] text-neutral-500">
        <span className="flex items-baseline gap-2">
          descrição
          {vocab && (
            <Contador
              n={form.descricao.trim().length}
              min={vocab.descricao[0]}
              max={vocab.descricao[1]}
            />
          )}
        </span>
        <textarea
          className="input min-h-[74px] resize-y text-[12.5px]"
          value={form.descricao}
          onChange={(e) => mudar("descricao", e.target.value)}
          placeholder="o resultado, não o tema — é o texto do card e do compartilhamento"
        />
      </label>

      <label className="flex flex-col gap-1 text-[12px] text-neutral-500">
        pilar
        <select
          className="input text-[12.5px]"
          value={form.pilar}
          onChange={(e) => mudar("pilar", e.target.value)}
        >
          <option value="">—</option>
          {(vocab?.pilares ?? []).map((p) => (
            <option key={p} value={p}>
              {p}
            </option>
          ))}
        </select>
      </label>

      <label className="flex flex-col gap-1 text-[12px] text-neutral-500">
        data de publicação
        <input
          type="date"
          className="input text-[12.5px] disabled:opacity-60"
          disabled={post.estado === "publicado"}
          value={form.data_publicacao}
          onChange={(e) => mudar("data_publicacao", e.target.value)}
        />
      </label>

      <div className="flex flex-col gap-[6px] text-[12px] text-neutral-500">
        <span>
          tags{" "}
          <span className="tnum text-[11px] text-neutral-500">
            {form.tags.length}/{vocab?.tags_max ?? 5}
          </span>
        </span>
        {/* Lista curada, não campo livre: tag nova entra no schema do blog
            antes de ser usada num post. */}
        <div className="flex flex-wrap gap-[5px]">
          {(vocab?.tags ?? []).map((t) => {
            const marcada = form.tags.includes(t);
            const cheio = form.tags.length >= (vocab?.tags_max ?? 5);
            return (
              <button
                key={t}
                type="button"
                disabled={!marcada && cheio}
                onClick={() =>
                  mudar(
                    "tags",
                    marcada ? form.tags.filter((x) => x !== t) : [...form.tags, t],
                  )
                }
                className={`rounded-[6px] border px-[8px] py-[3px] text-[11.5px] transition-colors ${
                  marcada
                    ? "border-[color-mix(in_srgb,var(--color-accent)_45%,transparent)] bg-[color-mix(in_srgb,var(--color-accent)_14%,transparent)] text-accent-200"
                    : "border-divider text-neutral-500 hover:text-text disabled:opacity-40"
                }`}
              >
                {t}
              </button>
            );
          })}
        </div>
      </div>

      <div className="flex flex-col gap-[6px] text-[12px] text-neutral-500">
        <span>origem (caminho relativo, sem /home nem /mnt)</span>
        {form.origem.map((item, i) => {
          const chave = Object.keys(item)[0] ?? "vault";
          return (
            <div key={i} className="flex gap-1">
              <select
                className="input w-[92px] text-[12px]"
                value={chave}
                onChange={(e) => {
                  const nova = [...form.origem];
                  nova[i] = { [e.target.value]: item[chave] ?? "" };
                  mudar("origem", nova);
                }}
              >
                <option value="vault">vault</option>
                <option value="copiloto">copiloto</option>
              </select>
              <input
                className="input flex-1 font-mono text-[12px]"
                value={item[chave] ?? ""}
                onChange={(e) => {
                  const nova = [...form.origem];
                  nova[i] = { [chave]: e.target.value };
                  mudar("origem", nova);
                }}
                placeholder="docs/fase03.md"
              />
              <button
                type="button"
                className="btn btn-ghost px-2 text-[12px]"
                onClick={() =>
                  mudar(
                    "origem",
                    form.origem.filter((_, j) => j !== i),
                  )
                }
              >
                ×
              </button>
            </div>
          );
        })}
        <button
          type="button"
          className="btn btn-secondary w-fit py-[4px] text-[12px]"
          onClick={() => mudar("origem", [...form.origem, { vault: "" }])}
        >
          + origem
        </button>
      </div>

      {d.frontmatter_erros.length > 0 && (
        <ul className="m-0 flex list-none flex-col gap-1 p-0 text-[11.5px] text-accent-300">
          {d.frontmatter_erros.map((e, i) => (
            <li key={i}>✗ {e}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
