"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { Icone } from "@/components/icones";
import { liquido } from "@/components/simulado/Questao";
import { Cabecalho, Erro, plural } from "@/components/ui";
import { api, ApiErro } from "@/lib/api";
import type { CelulaSemana, EstadoSimulado, TopicoQuadro } from "@/lib/tipos";

function data(iso: string): string {
  return new Intl.DateTimeFormat("pt-BR", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(iso));
}

function semana(iso: string): string {
  const [a, m, d] = iso.split("-").map(Number);
  return new Intl.DateTimeFormat("pt-BR", { day: "numeric", month: "short" }).format(
    new Date(a, m - 1, d),
  );
}

function duracao(s: number | null): string {
  if (s === null) return "";
  const min = Math.round(s / 60);
  return min >= 60 ? `${Math.floor(min / 60)}h${String(min % 60).padStart(2, "0")}` : `${min} min`;
}

/** O estoque de um tópico: inéditas que ainda não caíram em simulado. */
function Estoque({ t, onGerar }: { t: TopicoQuadro; onGerar: (id: string) => void }) {
  const g = t.geracao;
  if (g?.estado === "gerando") {
    return <span className="text-[12px] text-accent">escrevendo inéditas…</span>;
  }
  return (
    <span className="flex flex-wrap items-center justify-end gap-x-3 gap-y-1 text-[12px]">
      <span className={t.falta > 0 ? "text-accent-300" : "text-neutral-500"}>
        {plural(t.ineditas, "inédita", "inéditas")} de {t.questoes}
      </span>
      {g?.estado === "ok" && g.criadas ? (
        <span className="text-neutral-500">+{g.criadas} escritas</span>
      ) : null}
      {g?.estado === "erro" && (
        <span className="text-accent-300" title={g.erro ?? ""}>
          a última geração falhou
        </span>
      )}
      {(t.falta > 0 || g?.estado === "erro") && (
        <button type="button" onClick={() => onGerar(t.id)} className="btn btn-ghost px-2 py-[2px] text-[12px]">
          gerar inéditas
        </button>
      )}
    </span>
  );
}

function Celula({ c }: { c: CelulaSemana }) {
  if (!c) return <span className="text-neutral-500">—</span>;
  const cor =
    c.aproveitamento >= 50 ? "text-accent" : c.aproveitamento > 0 ? "text-text" : "text-accent-300";
  return (
    <span title={`${c.certos} certos · ${c.erros} erros · ${c.brancos} em branco · líquido ${liquido(c.liquido)} em ${c.itens}`}>
      <span className={`text-[14px] ${cor}`}>{Math.round(c.aproveitamento)}%</span>
      <span className="block text-[11px] text-neutral-500">
        {liquido(c.liquido)} em {c.itens}
      </span>
    </span>
  );
}

export default function Page() {
  const router = useRouter();
  const [estado, setEstado] = useState<EstadoSimulado | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [montando, setMontando] = useState(false);

  const carregar = useCallback(() => {
    api.simulado().then(setEstado).catch((e) => setErro(String(e.message ?? e)));
  }, []);
  useEffect(carregar, [carregar]);

  // Enquanto alguma geração roda, a tela se atualiza sozinha.
  const gerando = estado?.proximo.materias.some((m) =>
    m.topicos.some((t) => t.geracao?.estado === "gerando"),
  );
  useEffect(() => {
    if (!gerando) return;
    const t = setInterval(carregar, 15_000);
    return () => clearInterval(t);
  }, [gerando, carregar]);

  async function comecar() {
    setMontando(true);
    try {
      const s = await api.iniciarSimulado();
      router.push(`/simulado/prova?id=${s.id}`);
    } catch (e) {
      setErro(e instanceof ApiErro ? e.message : String(e));
      setMontando(false);
    }
  }

  async function gerar(id: string) {
    try {
      await api.gerarIneditas([id]);
      carregar();
    } catch (e) {
      setErro(e instanceof ApiErro ? e.message : String(e));
    }
  }

  if (erro) {
    return (
      <div className="px-[clamp(24px,4vw,56px)] py-[34px]">
        <Erro>{erro}</Erro>
      </div>
    );
  }
  if (!estado) {
    return <div className="px-[clamp(24px,4vw,56px)] py-[34px] text-[13px] text-neutral-500">carregando…</div>;
  }

  const proximo = (estado.historico[0]?.numero ?? 0) + 1;
  const { itens } = estado.proximo;
  const completo = itens === estado.total_edital;
  const des = estado.desempenho;

  return (
    <div className="max-w-[920px] px-[clamp(24px,4vw,56px)] py-[34px]">
      <h1 className="m-0 mb-2 text-[clamp(28px,3.4vw,38px)] leading-[1.08] tracking-[-0.02em]">Simulado do edital</h1>
      <p className="m-0 mb-8 max-w-[66ch] text-[14.5px] text-muted">
        COREN-SP 2026 (Quadrix), Analista Ciências de Dados e IA: 120 itens certo/errado na prova. O simulado
        cresce com o seu estudo: entra só a matéria em que você já fez questões em Módulos, e ela entra com a
        quantidade de itens da prova de verdade, dividida entre os tópicos estudados pelo peso da banca. Quando
        todas as matérias tiverem tópico estudado, é a prova completa.
      </p>

      {estado.em_andamento && (
        <section className="mb-10">
          <Cabecalho>Em andamento</Cabecalho>
          <div className="card flex flex-wrap items-center justify-between gap-4">
            <div>
              <div className="text-[17px]">Simulado nº {estado.em_andamento.numero}</div>
              <div className="tnum mt-1 text-[13px] text-muted">
                {estado.em_andamento.respondidas} de {estado.em_andamento.total} marcados · começou em{" "}
                {data(estado.em_andamento.iniciado_em)}
              </div>
            </div>
            <Link href={`/simulado/prova?id=${estado.em_andamento.id}`} className="btn btn-primary px-[18px] py-[10px]">
              Continuar
              <Icone nome="seta" />
            </Link>
          </div>
        </section>
      )}

      {!estado.em_andamento && (
        <section className="mb-10">
          <Cabecalho>
            Simulado nº {proximo} · {itens} de {estado.total_edital} itens
            {completo ? " (prova completa)" : ""}
          </Cabecalho>
          {itens === 0 ? (
            <div className="card text-[14px] text-muted">
              Nenhum tópico estudado ainda. Faça questões de um tópico em{" "}
              <Link href="/modulos" className="text-accent-300 underline underline-offset-2">
                Módulos
              </Link>{" "}
              e ele entra aqui.
            </div>
          ) : (
            <div className="card overflow-x-auto">
              <table className="tnum mb-5 w-full border-collapse text-[14px]">
                <thead>
                  <tr className="text-left text-[11px] uppercase tracking-[0.08em] text-neutral-500">
                    <th className="pb-2 font-normal">Matéria e tópicos estudados</th>
                    <th className="pb-2 text-right font-normal">Itens</th>
                    <th className="pb-2 text-right font-normal">Estoque</th>
                  </tr>
                </thead>
                {estado.proximo.materias.map((m) => (
                  <tbody key={m.materia}>
                    <tr className="border-t border-divider">
                      <td className="pb-1 pt-3 text-[15px]">{m.nome}</td>
                      <td className="pb-1 pt-3 text-right">
                        {m.itens}
                        {m.itens < m.itens_edital && (
                          <span className="text-accent-300"> de {m.itens_edital}</span>
                        )}
                      </td>
                      <td />
                    </tr>
                    {m.topicos.map((t) => (
                      <tr key={t.id}>
                        <td className="py-[3px] pl-4 text-[13.5px] text-muted">{t.nome}</td>
                        <td className="py-[3px] text-right text-[13.5px] text-muted">{t.itens}</td>
                        <td className="py-[3px] pl-4 text-right">
                          <Estoque t={t} onGerar={(id) => void gerar(id)} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                ))}
              </table>
              <p className="m-0 mb-5 max-w-[66ch] text-[13px] text-muted">
                Nota da Quadrix (edital, 11.4.3): certo +1, errado −1, em branco 0. Corte proporcional deste
                simulado: {estado.proximo.corte.toLocaleString("pt-BR")} pontos líquidos (na prova, 34 de 120). Até
                30% dos itens de cada tópico são questões que você errou no simulado anterior; o resto, as que
                ainda não caíram. Quando as inéditas de um tópico acabam, a entrega pede questões novas no padrão
                Quadrix, só do que o edital cobra.
              </p>
              <button
                type="button"
                onClick={comecar}
                disabled={montando}
                className="btn btn-primary px-[18px] py-[10px] text-[15px]"
              >
                {montando ? "montando…" : "Começar o simulado"}
                <Icone nome="seta" />
              </button>
            </div>
          )}
        </section>
      )}

      {estado.faltam.length > 0 && (
        <section className="mb-10">
          <Cabecalho>Ainda fora do simulado</Cabecalho>
          <ul className="card m-0 list-none py-1">
            {estado.faltam.map((f) => (
              <li key={f.materia} className="flex flex-wrap items-baseline gap-x-4 border-b border-divider py-[10px] text-[14px] last:border-b-0">
                <span className="min-w-0 flex-1">{f.nome}</span>
                <span className="tnum text-muted">{f.itens} itens</span>
                <span className="w-full text-[12px] text-neutral-500 sm:w-auto">
                  {f.topicos.length
                    ? "entra quando você fizer questões de um tópico dela"
                    : "sem questões no acervo ainda"}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="mb-10">
        <Cabecalho>Desempenho semanal por tópico</Cabecalho>
        {des.topicos.length === 0 ? (
          <p className="m-0 text-[14px] text-muted">Aparece depois do primeiro simulado entregue.</p>
        ) : (
          <div className="card overflow-x-auto">
            <table className="tnum w-full border-collapse text-[13.5px]">
              <thead>
                <tr className="text-left text-[11px] uppercase tracking-[0.08em] text-neutral-500">
                  <th className="pb-2 font-normal">Tópico</th>
                  {des.semanas.map((s) => (
                    <th key={s} className="whitespace-nowrap pb-2 pl-4 text-right font-normal">
                      sem. {semana(s)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {des.topicos.map((t) => (
                  <tr key={t.topico} className="border-t border-divider">
                    <td className="py-2">
                      {t.topico}
                      <span className="block text-[11.5px] text-neutral-500">{t.materia_nome}</span>
                    </td>
                    {t.semanas.map((c, i) => (
                      <td key={des.semanas[i]} className="py-2 pl-4 text-right">
                        <Celula c={c} />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="m-0 mt-3 text-[12px] text-neutral-500">
              Aproveitamento = (certos − erros) ÷ itens, a nota líquida da Quadrix. Abaixo de 0% o chute está
              custando ponto: vale mais deixar em branco.
            </p>
          </div>
        )}
      </section>

      {estado.historico.length > 0 && (
        <section>
          <Cabecalho>Simulados feitos</Cabecalho>
          <ul className="card m-0 list-none py-1">
            {estado.historico.map((s) => {
              const passou = (s.liquido ?? 0) >= s.corte;
              return (
                <li key={s.id} className="border-b border-divider last:border-b-0">
                  <Link
                    href={`/simulado/resultado?id=${s.id}`}
                    className="flex flex-wrap items-center gap-x-4 gap-y-1 py-3 text-text no-underline hover:text-accent"
                  >
                    <span className="w-[56px] text-[14px]">nº {s.numero}</span>
                    <span className="tnum text-[13px] text-neutral-500">
                      {s.finalizado_em ? data(s.finalizado_em) : ""} · {duracao(s.duracao_s)}
                    </span>
                    <span className="min-w-0 flex-1 truncate text-[12px] text-neutral-500">{s.materias.join(", ")}</span>
                    <span className="tnum text-[13px] text-muted">
                      {s.certos}C · {s.erros}E · {s.brancos} em branco
                    </span>
                    <span className="tnum w-[84px] text-right text-[16px] font-medium">
                      {liquido(s.liquido ?? 0)}
                      <span className="text-[12px] font-normal text-neutral-500">/{s.total}</span>
                    </span>
                    <span className={`w-[104px] text-right text-[12px] ${passou ? "text-accent" : "text-neutral-500"}`}>
                      {passou ? "acima do corte" : "abaixo do corte"}
                    </span>
                  </Link>
                </li>
              );
            })}
          </ul>
        </section>
      )}
    </div>
  );
}
