/** PR, checks e merge: o caminho do post até o site. */

import type { PostDetalhe, SituacaoPr } from "@/lib/tipos";

import type { Form } from "./form";

export function Publicacao({
  form,
  post,
  pr,
  publicando,
  sujo,
  abrirPr,
  publicar,
}: {
  form: Form;
  post: PostDetalhe;
  pr: SituacaoPr | null;
  publicando: boolean;
  sujo: boolean;
  abrirPr: (f: Form, p: PostDetalhe) => Promise<void>;
  publicar: () => Promise<void>;
}) {
  const d = post.diagnostico;
  return (
    <div className="card flex flex-col gap-3">
      <div className="flex items-baseline gap-2">
        <span className="card-kicker">publicação</span>
        {post.publicado_em && (
          <a
            href={`https://pabloortiz.dev/blog/${post.slug}`}
            target="_blank"
            rel="noopener"
            className="ml-auto text-[12px] text-accent"
          >
            ver no ar ↗
          </a>
        )}
      </div>

      {post.pr_aberto ? (
        <>
          <a
            href={post.pr_url ?? "#"}
            target="_blank"
            rel="noopener"
            className="text-[13px] text-accent"
          >
            PR #{post.pr_numero} ↗
            {post.estado === "publicado" ? " · atualização" : ""}
          </a>

          {pr?.checks?.length ? (
            <ul className="m-0 flex list-none flex-col gap-1 p-0">
              {pr.checks.map((c) => (
                <li key={c.nome} className="text-[12px]">
                  <span
                    className={
                      c.resultado === "SUCCESS"
                        ? "text-accent"
                        : c.resultado === "FAILURE"
                          ? "text-accent-300"
                          : "text-neutral-500"
                    }
                  >
                    {c.resultado === "SUCCESS"
                      ? "✓"
                      : c.resultado === "FAILURE"
                        ? "✗"
                        : "◌"}{" "}
                    {c.nome}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="m-0 text-[12px] text-neutral-500">
              {pr ? "o CI ainda não começou" : "consultando…"}
            </p>
          )}

          <button
            type="button"
            className="btn btn-primary w-fit"
            disabled={publicando || !pr?.mergeavel}
            title={pr?.mergeavel ? "" : "esperando os checks fecharem em verde"}
            onClick={() => void publicar()}
          >
            {publicando
              ? "publicando…"
              : post.estado === "publicado"
                ? "publicar a atualização (merge)"
                : "publicar (merge na main)"}
          </button>
        </>
      ) : post.estado === "pronto" ? (
        <>
          <p className="m-0 text-[12px] leading-[1.55] text-neutral-500">
            Abre uma branch a partir da <code>main</code>, commita{" "}
            <strong>só o arquivo deste post</strong> e abre o PR. O resto
            do repo do blog fica onde está, e nada é mergeado sem você.
          </p>
          <button
            type="button"
            className="btn btn-primary w-fit"
            disabled={publicando}
            onClick={() => void abrirPr(form, post)}
          >
            {publicando ? "abrindo…" : "abrir PR"}
          </button>
        </>
      ) : post.alteracoes_nao_publicadas || sujo ? (
        <>
          <p className="m-0 text-[12px] leading-[1.55] text-accent-300">
            Você editou este post depois de publicado. O site ainda mostra a
            versão anterior.
          </p>
          <p className="m-0 text-[12px] leading-[1.55] text-neutral-500">
            Publicar a atualização abre um PR com o arquivo novo e{" "}
            <code>atualizado: hoje</code> no frontmatter — o blog mostra
            &ldquo;atualizado em&rdquo; embaixo do título. A data de publicação
            não muda.
          </p>
          <button
            type="button"
            className="btn btn-primary w-fit"
            disabled={publicando || !d.exportavel}
            title={d.exportavel ? "" : "faltam camadas, frontmatter ou {{FALTA}}"}
            onClick={() => void abrirPr(form, post)}
          >
            {publicando ? "abrindo…" : "publicar a atualização"}
          </button>
        </>
      ) : (
        <p className="m-0 text-[12px] leading-[1.55] text-neutral-500">
          No ar
          {post.atualizado ? `, atualizado em ${post.atualizado.split("-").reverse().join("/")}` : ""}.
          Para corrigir, edite o texto aqui — fica guardado, e o site só muda
          quando você publicar a atualização.
        </p>
      )}
    </div>
  );
}
