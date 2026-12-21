"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { CorpoQuestao, Corrigida, PorQue, liquido } from "@/components/simulado/Questao";
import { Cabecalho, Erro, plural } from "@/components/ui";
import { api } from "@/lib/api";
import type { Placar, ResultadoSimulado } from "@/lib/tipos";

function Placar_({ p }: { p: Placar }) {
  return (
    <span className="tnum text-[13px] text-muted">
      {p.certos}C · {p.erros}E · {p.brancos} em branco
    </span>
  );
}

function pct(p: Placar): number {
  return p.itens ? Math.round((100 * p.liquido) / p.itens) : 0;
}

function Resultado() {
  const id = useSearchParams().get("id") ?? "";
  const [res, setRes] = useState<ResultadoSimulado | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [todos, setTodos] = useState(false);

  useEffect(() => {
    api.resultado(id).then(setRes).catch((e) => setErro(String(e.message ?? e)));
  }, [id]);

  if (erro) {
    return (
      <div className="px-[clamp(24px,4vw,56px)] py-[34px]">
        <Erro>{erro}</Erro>
      </div>
    );
  }
  if (!res) {
    return <div className="px-[clamp(24px,4vw,56px)] py-[34px] text-[13px] text-neutral-500">corrigindo…</div>;
  }

  const liq = res.liquido ?? 0;
  const acima = liq >= res.corte;
  const naoCertos = res.itens.filter((it) => it.acertou !== true);
  const mostrar = todos ? res.itens : naoCertos;

  return (
    <div className="max-w-[880px] px-[clamp(24px,4vw,56px)] py-[34px]">
      <Link href="/simulado" className="text-[13px] text-neutral-500 no-underline hover:text-text">
        ← Simulado
      </Link>

      <div className="mb-10 mt-4 flex flex-wrap items-end gap-x-10 gap-y-4">
        <div>
          <div className="text-[12px] uppercase tracking-[0.08em] text-accent">Simulado nº {res.numero}</div>
          <div className="tnum font-heading text-[clamp(52px,7vw,76px)] font-medium leading-none tracking-[-0.03em]">
            {liquido(liq)}
            <span className="text-[0.4em] font-normal text-neutral-500"> / {res.total}</span>
          </div>
        </div>
        <div className="pb-2 text-[14px] text-muted">
          <div className={`text-[15px] ${acima ? "text-accent" : "text-text"}`}>
            {acima ? "Acima" : "Abaixo"} do corte proporcional ({res.corte.toLocaleString("pt-BR")})
          </div>
          <div className="tnum mt-1">
            {res.certos} certos − {res.erros} erros = {liquido(liq)} · {res.brancos} em branco
          </div>
          <div className="mt-1 text-[12.5px] text-neutral-500">
            Na prova: mínimo de {res.minimo_total} líquidos em 120 (edital, 11.4.4)
          </div>
        </div>
      </div>

      <section className="mb-10">
        <Cabecalho>Por área (mínimos do edital)</Cabecalho>
        <div className="overflow-x-auto">
          <table className="tnum w-full border-collapse text-[14px]">
            <tbody>
              {res.areas.map((a) => (
                <tr key={a.area} className="border-b border-divider">
                  <td className="py-[10px]">
                    {a.nome}
                    <span className="block text-[12px] text-neutral-500">
                      {a.itens} de {a.itens_edital} itens · na prova, mínimo {a.minimo_edital}
                    </span>
                  </td>
                  <td className="py-[10px] text-right">
                    <Placar_ p={a} />
                  </td>
                  <td className="w-[90px] py-[10px] text-right text-[16px]">{liquido(a.liquido)}</td>
                  <td className={`w-[130px] py-[10px] text-right text-[12px] ${a.liquido >= a.corte ? "text-accent" : "text-accent-300"}`}>
                    corte {a.corte.toLocaleString("pt-BR")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="mb-10">
        <Cabecalho>Por tópico</Cabecalho>
        <div className="flex flex-col gap-6">
          {res.materias_resultado.map((m) => (
            <div key={m.materia}>
              <div className="mb-2 flex items-baseline gap-3">
                <span className="text-[12px] uppercase tracking-[0.08em] text-neutral-500">{m.nome}</span>
                <span className="tnum ml-auto text-[13px] text-muted">
                  {liquido(m.liquido)} em {m.itens}
                </span>
              </div>
              <ul className="card m-0 list-none py-1">
                {m.topicos.map((t) => (
                  <li key={t.topico} className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-divider py-[10px] last:border-b-0">
                    <span className="min-w-0 flex-1 text-[14.5px]">{t.topico}</span>
                    <Placar_ p={t} />
                    <span className={`tnum w-[64px] text-right text-[14px] ${pct(t) >= 50 ? "text-accent" : pct(t) > 0 ? "text-text" : "text-accent-300"}`}>
                      {pct(t)}%
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
        <p className="m-0 mt-3 text-[12px] text-neutral-500">
          % = (certos − erros) ÷ itens. O tópico com menor % é o que mais precisa de estudo amanhã.
        </p>
      </section>

      <section>
        <div className="mb-4 flex flex-wrap items-baseline gap-3">
          <Cabecalho>
            {todos ? `Todos os ${res.total} itens` : plural(naoCertos.length, "item errado ou em branco", "itens errados ou em branco")}
          </Cabecalho>
          <button type="button" onClick={() => setTodos((v) => !v)} className="btn btn-ghost ml-auto px-2 text-[12.5px]">
            {todos ? "só errados e em branco" : "ver todos"}
          </button>
        </div>
        {mostrar.length === 0 ? (
          <p className="m-0 text-[14px] text-muted">Nenhum erro e nenhum branco.</p>
        ) : (
          <div className="flex flex-col gap-4">
            {mostrar.map((it) => (
              <details key={it.ordem} className="card group" open={it.acertou !== true}>
                <summary className="flex cursor-pointer list-none flex-wrap items-baseline gap-x-3 gap-y-1">
                  <span className="tnum text-[13px] text-neutral-500">Item {it.ordem}</span>
                  <span className="text-[15px]">{it.topico}</span>
                  {it.revisao && <span className="tag tag-outline">voltou por erro anterior</span>}
                  <span
                    className={`tnum ml-auto text-[12.5px] ${it.acertou ? "text-accent" : it.resposta ? "text-accent-300" : "text-muted"}`}
                  >
                    {it.resposta ? `marcou ${it.resposta}` : "em branco"} · gabarito {it.questao.gabarito}
                    {it.acertou ? " · +1" : it.resposta ? " · −1" : " · 0"}
                  </span>
                </summary>
                <div className="mt-5">
                  <CorpoQuestao q={it.questao} />
                  <Corrigida q={it.questao} resposta={it.resposta} />
                  <PorQue q={it.questao} />
                </div>
              </details>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

export default function Page() {
  return (
    <Suspense fallback={<div className="px-[clamp(24px,4vw,56px)] py-[34px] text-[13px] text-neutral-500">corrigindo…</div>}>
      <Resultado />
    </Suspense>
  );
}
