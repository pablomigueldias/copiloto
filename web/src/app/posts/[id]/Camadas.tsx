/** A régua dos públicos, medida pelo servidor. */

import type { Camada, PostDetalhe } from "@/lib/tipos";

const PUBLICO: Record<string, string> = {
  entusiasta: "entusiasta",
  cliente: "cliente",
  tecnico: "técnico",
  recrutador: "recrutador",
  todos: "todos",
};

function CamadaCartao({ camada }: { camada: Camada }) {
  return (
    <div className="card flex flex-col gap-[7px] p-[14px]">
      <div className="flex items-baseline gap-2">
        <span className={camada.ok ? "text-accent" : "text-accent-300"}>
          {camada.ok ? "●" : "○"}
        </span>
        <span className="text-[13.5px]">{camada.rotulo}</span>
        <span className="card-kicker ml-auto">{PUBLICO[camada.publico]}</span>
      </div>
      <p className="m-0 text-[12px] italic text-neutral-500">{camada.pergunta}</p>
      <ul className="m-0 flex list-none flex-col gap-[5px] p-0">
        {camada.sinais.map((s, i) => (
          <li key={i} className="text-[12px]">
            <span className={s.ok ? "text-neutral-500" : "text-accent-300"}>
              {s.ok ? "✓" : "✗"} {s.texto}
            </span>
            {!s.ok && s.dica && (
              <div className="mt-[3px] pl-[14px] text-[11.5px] leading-[1.5] text-neutral-500">
                {s.dica}
              </div>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function Camadas({
  post,
}: {
  post: PostDetalhe;
}) {
  const d = post.diagnostico;
  return (
    <div>
      <div className="mb-2 flex items-baseline gap-2">
        <h2 className="m-0 text-[15px]">As cinco camadas</h2>
        <span className={`text-[11.5px] ${d.camadas_ok ? "text-accent" : "text-accent-300"}`}>
          {d.camadas_ok ? "fechadas" : `${d.falta.length} pendente(s)`}
        </span>
      </div>
      <p className="m-0 mb-3 text-[12px] leading-[1.5] text-neutral-500">
        Uma por público que chega ao blog. Todo sinal é medido no texto —
        nenhum depende de eu me julgar honestamente às 23h.
      </p>
      <div className="flex flex-col gap-2">
        {d.camadas.map((c) => (
          <CamadaCartao key={c.id} camada={c} />
        ))}
      </div>
    </div>
  );
}
