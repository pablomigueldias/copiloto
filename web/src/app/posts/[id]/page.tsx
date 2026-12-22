"use client";

/**
 * O editor de um post — texto à esquerda, a régua dos quatro públicos à direita.
 *
 * Duas decisões de comportamento que valem mais que a aparência:
 *
 * 1. **Autosave com diff.** O que vai no PATCH é só o campo que mudou. Mandar o
 *    objeto inteiro a cada tecla faria duas abas abertas sobrescreverem uma à
 *    outra, e faria o backend versionar o corpo a cada salvamento de descrição.
 * 2. **O diagnóstico vem do servidor.** Nenhuma camada é medida aqui: a régua
 *    mora em `app/dominios/blog/camadas.py`, que é a mesma que o portão do `pronto` usa.
 *    Medir de novo no front seria manter duas réguas — e a hora em que elas
 *    discordarem é a hora em que eu deixo de confiar nas duas.
 */

import Link from "next/link";
import { useParams } from "next/navigation";

import { Aviso } from "@/components/Dialogo";
import { Cabecalho, Erro } from "@/components/ui";

import { Camadas } from "./Camadas";
import { Etapas } from "./Etapas";
import { Frontmatter } from "./Frontmatter";
import { Linkedin } from "./Linkedin";
import { Publicacao } from "./Publicacao";
import { RascunhoAutomatico } from "./RascunhoAutomatico";
import { useEditor } from "./useEditor";

export default function Editor() {
  const { id } = useParams<{ id: string }>();
  const {
    post,
    form,
    vocab,
    versoes,
    previa,
    setPrevia,
    erro,
    salvando,
    montandoPrevia,
    pr,
    publicando,
    gerar,
    gerando,
    pendentes,
    aberturas,
    motivoAbertura,
    fonte,
    corpoRef,
    aviso,
    fechar,
    sujo,
    salvar,
    mudar,
    marcarPronto,
    mudarEstado,
    verComoFica,
    abrirPr,
    publicar,
    exportar,
    gerarRascunho,
    gerarLinkedin,
    trocarAbertura,
    copiarLinkedin,
    marcarPostado,
    irParaFalta,
    atalhoNoCorpo,
    verFonte,
    verMdx,
  } = useEditor(id);

  if (erro) return <div className="p-8"><Erro>{erro}</Erro></div>;
  if (!post || !form) return <p className="p-8 text-[13px] text-neutral-500">carregando…</p>;

  const d = post.diagnostico;

  return (
    <div className="px-[clamp(24px,4vw,56px)] pb-14 pt-[34px]">
      <Cabecalho>
        <Link href="/posts" className="text-accent no-underline">
          Redação
        </Link>{" "}
        · {post.estado}
      </Cabecalho>

      {post.estado !== "arquivado" && (
        <Etapas post={post} />
      )}

      {post.estado === "publicado" && (
        <p
          className={`m-0 mb-5 max-w-[80ch] text-[13px] leading-[1.55] ${
            post.alteracoes_nao_publicadas ? "text-accent-300" : "text-neutral-500"
          }`}
        >
          {post.alteracoes_nao_publicadas
            ? "Há alterações guardadas que o site ainda não tem. Quando terminar, use “publicar a atualização” no cartão Publicação."
            : "Este post está no ar. Pode editar: fica guardado aqui, e o site só muda quando você publicar a atualização."}
        </p>
      )}

      <div className="flex flex-col gap-6 lg:flex-row">
        {/* ── o texto ──────────────────────────────────────────── */}
        <div className="flex min-w-0 flex-1 flex-col gap-4">
          <input
            className="input font-heading text-[26px] leading-[1.2]"
            value={form.titulo}
            onChange={(e) => mudar("titulo", e.target.value)}
            placeholder="título do post"
          />

          <div className="flex flex-wrap items-center gap-3 text-[11.5px] text-neutral-500">
            <span className="tnum">{d.palavras} palavras</span>
            <span className="tnum">{d.minutos} min de leitura</span>
            <span>
              {salvando ? "salvando…" : sujo ? "com alterações não salvas" : "salvo"}
            </span>
            {versoes.length > 0 && (
              <span className="tnum">
                {versoes.length} versão(ões) guardada(s) · última v{versoes[0].numero}
              </span>
            )}
          </div>

          {d.faltas.length > 0 && (
            <div className="card flex flex-col gap-2 border-[color-mix(in_srgb,var(--color-accent)_35%,transparent)] py-3">
              <span className="card-kicker text-accent-300">
                {d.faltas.length} {"{{FALTA}}"} para preencher — o pronto espera por eles
              </span>
              <ol className="m-0 flex list-none flex-col gap-1 p-0">
                {d.faltas.map((f, i) => (
                  <li key={i}>
                    <button
                      type="button"
                      className="text-left text-[12.5px] text-text hover:text-accent"
                      onClick={() => irParaFalta(i)}
                    >
                      {i + 1}. {f || "(sem pergunta)"} <span className="text-accent">→</span>
                    </button>
                  </li>
                ))}
              </ol>
            </div>
          )}

          <textarea
            ref={corpoRef}
            className="input min-h-[62vh] resize-y font-mono text-[13.5px] leading-[1.7]"
            value={form.corpo}
            onKeyDown={atalhoNoCorpo}
            onChange={(e) => mudar("corpo", e.target.value)}
            placeholder={
              "Abra com uma cena concreta, não com \"neste post vou falar\".\n\n## O problema\n\n…"
            }
          />
          <p className="m-0 -mt-2 text-[11px] text-neutral-500">
            Ctrl+B negrito · Ctrl+I itálico · Ctrl+E código · Ctrl+K link · Ctrl+S salvar
          </p>

          <details className="card">
            <summary className="cursor-pointer text-[13px] text-muted">
              Notas privadas — nunca vão para o MDX
            </summary>
            <textarea
              className="input mt-3 min-h-[120px] resize-y text-[13px]"
              value={form.notas}
              onChange={(e) => mudar("notas", e.target.value)}
              placeholder="link solto, nome de cliente, raciocínio de bastidor…"
            />
          </details>

          {previa !== null && (
            <div className="card">
              <div className="mb-2 flex items-center gap-3">
                <span className="card-kicker">o .mdx que sairia</span>
                <button
                  type="button"
                  className="btn btn-ghost ml-auto text-[12px]"
                  onClick={() => setPrevia(null)}
                >
                  fechar
                </button>
              </div>
              <pre className="m-0 max-h-[50vh] overflow-auto whitespace-pre-wrap rounded-[8px] border border-divider bg-[color-mix(in_srgb,black_20%,transparent)] p-3 font-mono text-[12px] leading-[1.6] text-muted">
                {previa}
              </pre>
            </div>
          )}
        </div>

        {/* ── a régua e o frontmatter ──────────────────────────── */}
        <aside className="flex w-full flex-none flex-col gap-4 lg:w-[360px]">
          {(post.estado === "pauta" || post.estado === "rascunho") && (
            <RascunhoAutomatico
              form={form}
              post={post}
              gerar={gerar}
              gerando={gerando}
              pendentes={pendentes}
              fonte={fonte}
              gerarRascunho={gerarRascunho}
              verFonte={verFonte}
            />
          )}

          <Camadas post={post} />

          <Frontmatter form={form} post={post} vocab={vocab} mudar={mudar} />

          {/* A esteira: PR, checks e o merge. Aparece a partir do `pronto` e
              continua depois de publicado — é por aqui que a correção de um
              post no ar volta para o site. */}
          {(post.estado === "pronto" || post.estado === "publicado" || post.pr_aberto) && (
            <Publicacao
              form={form}
              post={post}
              pr={pr}
              publicando={publicando}
              sujo={sujo}
              abrirPr={abrirPr}
              publicar={publicar}
            />
          )}

          {(post.estado === "pronto" || post.estado === "publicado") && (
            <Linkedin
              form={form}
              post={post}
              gerar={gerar}
              gerando={gerando}
              aberturas={aberturas}
              motivoAbertura={motivoAbertura}
              mudar={mudar}
              gerarLinkedin={gerarLinkedin}
              trocarAbertura={trocarAbertura}
              copiarLinkedin={copiarLinkedin}
              marcarPostado={marcarPostado}
            />
          )}

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => void salvar(form, post)}
              disabled={!sujo || salvando}
            >
              salvar
            </button>
            <button
              type="button"
              className="btn btn-ghost"
              onClick={verMdx}
            >
              ver o MDX
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              disabled={montandoPrevia || !post.slug}
              title={post.slug ? "" : "precisa de slug: é o nome do arquivo e a URL"}
              onClick={() => void verComoFica(form, post)}
            >
              {montandoPrevia ? "montando…" : "ver como fica"}
            </button>
            {post.estado === "publicado" ? null : post.estado !== "pronto" ? (
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => void marcarPronto(form, post)}
                disabled={!d.exportavel}
                title={d.exportavel ? "" : "faltam camadas ou frontmatter"}
              >
                marcar pronto
              </button>
            ) : (
              <button type="button" className="btn btn-primary" onClick={() => void exportar(form, post)}>
                exportar .mdx
              </button>
            )}
            {post.estado !== "arquivado" && (
              <button
                type="button"
                className="btn btn-ghost text-[12px]"
                onClick={() => void mudarEstado("arquivado")}
              >
                arquivar
              </button>
            )}
          </div>

          {post.exportado_em && !post.pr_numero && (
            <p className="m-0 text-[11.5px] leading-[1.5] text-neutral-500">
              Exportado à mão: o arquivo está no working tree do repo do blog, e
              o commit é seu. Pelo botão de publicar, nada disso é necessário —
              ele commita numa branch própria sem tocar na sua árvore.
            </p>
          )}
        </aside>
      </div>

      {aviso && <Aviso texto={aviso.texto} erro={aviso.erro} onFechar={fechar} />}
    </div>
  );
}
