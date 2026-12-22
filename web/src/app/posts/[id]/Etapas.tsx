/** Onde o post está no caminho até o ar. */

import type { EstadoPost, PostDetalhe } from "@/lib/tipos";

// O caminho de um post, para o indicador do topo. `arquivado` fica fora: é
// desvio, não etapa.
const ETAPAS: { estado: EstadoPost; rotulo: string }[] = [
  { estado: "pauta", rotulo: "pauta" },
  { estado: "rascunho", rotulo: "escrevendo" },
  { estado: "pronto", rotulo: "pronto" },
  { estado: "publicado", rotulo: "no ar" },
];

export function Etapas({
  post,
}: {
  post: PostDetalhe;
}) {
  return (
    <ol className="m-0 mb-6 flex list-none flex-wrap items-center gap-2 p-0 text-[12px]">
      {ETAPAS.map((etapa, i) => {
        const atual = ETAPAS.findIndex((x) => x.estado === post.estado);
        const feito = i < atual;
        const agora = i === atual;
        return (
          <li key={etapa.estado} className="flex items-center gap-2">
            {i > 0 && <span className="h-px w-5 bg-[var(--color-divider)]" />}
            <span
              className={`rounded-full border px-[10px] py-[3px] ${
                agora
                  ? "border-[color-mix(in_srgb,var(--color-accent)_55%,transparent)] bg-[color-mix(in_srgb,var(--color-accent)_14%,transparent)] text-accent-200"
                  : feito
                    ? "border-divider text-neutral-400"
                    : "border-divider text-neutral-500"
              }`}
            >
              {feito ? "✓ " : ""}
              {etapa.rotulo}
            </span>
          </li>
        );
      })}
    </ol>
  );
}
