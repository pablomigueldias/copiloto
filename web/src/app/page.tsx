"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { Icone } from "@/components/icones";
import { liquido } from "@/components/simulado/Questao";
import {
  Barra,
  Cabecalho,
  Erro,
  Numero,
  Vazio,
  plural,
} from "@/components/ui";
import { api } from "@/lib/api";
import { useAtualizar } from "@/lib/atualizar";
import { ehYoutube } from "@/lib/youtube";
import type { EstadoSimulado, ModuloResumo, Resumo } from "@/lib/tipos";

function Atalho({
  href,
  valor,
  titulo,
  detalhe,
  chama = false,
}: {
  href: string;
  valor: number | null;
  titulo: string;
  detalhe: string;
  chama?: boolean;
}) {
  return (
    <Link href={href} className="atalho" data-chama={chama ? "1" : undefined}>
      <span className="flex items-baseline justify-between gap-2">
        <span className="text-[14px] font-medium">{titulo}</span>
        <span className={`tnum text-[20px] leading-none ${chama ? "text-accent-300" : "text-neutral-400"}`}>
          {valor ?? "–"}
        </span>
      </span>
      <span className="text-[12.5px] text-neutral-400">{detalhe}</span>
    </Link>
  );
}

/** O que está esperando por mim. Cada contador falha sozinho e vira "–". */
function MeuDia() {
  const [dia, setDia] = useState<{
    vencendo: number | null;
    fila: number | null;
    rascunhos: number | null;
    followup: number | null;
  }>({ vencendo: null, fila: null, rascunhos: null, followup: null });

  const carregar = useCallback(() => {
    api
      .pendencias()
      .then((q) => {
        const limite = Date.now() + 7 * 86_400_000;
        const vencendo = q.itens.filter(
          (p) =>
            p.coluna !== "feito" &&
            p.prazo &&
            new Date(`${p.prazo}T23:59:59`).getTime() <= limite,
        ).length;
        setDia((d) => ({ ...d, vencendo }));
      })
      .catch(() => {});
    api
      .filaAprovacao()
      .then((f) => setDia((d) => ({ ...d, fila: f.total })))
      .catch(() => {});
    api
      .posts()
      .then((p) => setDia((d) => ({ ...d, rascunhos: p.por_estado?.rascunho ?? 0 })))
      .catch(() => {});
    api
      .metricasVagas()
      .then((m) => setDia((d) => ({ ...d, followup: m.para_fazer ?? 0 })))
      .catch(() => {});
  }, []);

  useEffect(carregar, [carregar]);
  useAtualizar(carregar);

  return (
    <section className="mb-9" aria-label="Meu dia">
      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Atalho
          href="/pendencias"
          titulo="Pendências"
          valor={dia.vencendo}
          detalhe="vencem em até 7 dias"
          chama={!!dia.vencendo}
        />
        <Atalho
          href="/fila"
          titulo="Para aprovar"
          valor={dia.fila}
          detalhe="textos esperando seu sim"
          chama={!!dia.fila}
        />
        <Atalho
          href="/candidaturas"
          titulo="Candidaturas"
          valor={dia.followup}
          detalhe="esperando algo de você"
          chama={!!dia.followup}
        />
        <Atalho
          href="/posts"
          titulo="Rascunhos"
          valor={dia.rascunhos}
          detalhe="posts começados"
        />
      </div>
    </section>
  );
}

export default function Hoje() {
  const router = useRouter();
  const [entrada, setEntrada] = useState("");
  const [resumo, setResumo] = useState<Resumo | null>(null);
  const [modulos, setModulos] = useState<ModuloResumo[] | null>(null);
  const [simulado, setSimulado] = useState<EstadoSimulado | null>(null);
  const [erro, setErro] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.resumo(), api.modulos(), api.simulado()])
      .then(([r, m, s]) => {
        setResumo(r);
        setModulos(m);
        setSimulado(s);
      })
      .catch((e) => setErro(String(e.message ?? e)));
  }, []);

  const hoje = new Intl.DateTimeFormat("pt-BR", {
    weekday: "long",
    day: "numeric",
    month: "long",
  }).format(new Date());

  const itens = simulado?.proximo.itens ?? 0;
  const ultimo = simulado?.historico[0];
  const naoVistas = modulos?.every((m) => m.questoes === 0) ?? false;

  return (
    <div className="max-w-[1180px] px-[clamp(24px,4vw,56px)] pb-14 pt-[34px]">
      <Cabecalho>{hoje}</Cabecalho>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          const t = entrada.trim();
          if (!t) return;
          if (!ehYoutube(t)) {
            router.push(`/conhecimento?q=${encodeURIComponent(t)}`);
            return;
          }
          setErro(null);
          api
            .lerYoutube(t)
            .then(() => router.push("/transcrever"))
            .catch((x) => setErro(String(x.message ?? x)));
        }}
        className="mb-6 flex max-w-[720px] items-stretch gap-2"
      >
        <input
          className="input min-h-[40px] flex-1 text-[15px]"
          aria-label="Perguntar às notas ou colar um link do YouTube"
          value={entrada}
          onChange={(e) => setEntrada(e.target.value)}
          placeholder="Pergunte às suas notas ou cole um link do YouTube"
          autoComplete="off"
        />
        <button type="submit" className="btn btn-secondary px-4 py-[9px]">
          {ehYoutube(entrada) ? "Criar nota" : "Perguntar"}
        </button>
      </form>

      <MeuDia />

      {erro && <Erro>{erro}</Erro>}

      <section className="flex flex-wrap items-end justify-between gap-6">
        <div className="min-w-0">
          <h1 className="tnum m-0 mb-3 text-[clamp(38px,4.6vw,56px)] leading-[1.04] tracking-[-0.02em]">
            {itens === 0 ? (
              <>
                Estude um tópico
                <br />
                e ele vira simulado
              </>
            ) : (
              <>
                Simulado de hoje:
                <br />
                {itens} de {simulado?.total_edital ?? 120} itens
              </>
            )}
          </h1>
          <p className="m-0 max-w-[52ch] text-[15px] text-muted">
            {itens === 0
              ? "Faça as questões de um tópico em Módulos. A matéria dele entra no simulado com a quantidade de itens da prova."
              : `${simulado!.proximo.materias.map((m) => m.nome).join(", ")}. Cada matéria entra com os itens da prova do COREN-SP, e o simulado cresce conforme você estuda.`}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link
            href="/simulado"
            className="btn btn-primary px-[18px] py-[10px] text-[15px]"
          >
            {simulado?.em_andamento ? "Continuar o simulado" : "Fazer o simulado"}
            <Icone nome="seta" />
          </Link>
          <Link href="/modulos" className="btn btn-secondary px-4 py-[10px]">
            Estudar um módulo
          </Link>
        </div>
      </section>

      <div className="my-[30px] flex flex-wrap gap-[38px]">
        <Numero valor={itens} rotulo="Itens no simulado" />
        <Numero valor={simulado?.historico.length ?? 0} rotulo="Simulados feitos" />
        {ultimo && (
          <Numero
            valor={liquido(ultimo.liquido ?? 0)}
            rotulo={`Líquido no último (de ${ultimo.total})`}
            cor={(ultimo.liquido ?? 0) >= ultimo.corte ? "text-accent" : "text-accent-300"}
          />
        )}
        <Numero valor={resumo?.respondidas_hoje ?? 0} rotulo="Respondidas hoje no estudo" />
        <Numero valor={resumo?.total ?? 0} rotulo="Questões no banco" />
      </div>
      <hr className="hr mb-[30px]" />

      <div className="grid grid-cols-1 items-start gap-[clamp(28px,4vw,64px)] lg:grid-cols-[minmax(0,7fr)_minmax(260px,3fr)]">
        <section>
          <div className="mb-4 flex items-baseline justify-between gap-4">
            <h2 className="m-0 text-[20px]">Progresso por módulo</h2>
            <div className="flex flex-wrap justify-end gap-x-[14px] gap-y-2 text-[11px] text-neutral-500">
              <span className="inline-flex items-center gap-[6px] whitespace-nowrap">
                <span className="h-[3px] w-[14px] rounded-sm bg-accent" />
                dominadas
              </span>
              <span className="inline-flex items-center gap-[6px] whitespace-nowrap">
                <span className="h-[3px] w-[14px] rounded-sm bg-accent-800" />
                com erro
              </span>
            </div>
          </div>

          {naoVistas || modulos?.length === 0 ? (
            <Vazio
              titulo="Nenhum módulo ainda"
              acao={{ href: "/modulos", rotulo: "Ver módulos" }}
            >
              Importe um acervo com{" "}
              <code className="font-mono text-[13px] text-accent-300">
                python scripts/importar_questoes.py
              </code>{" "}
              ou cadastre uma questão pela tela de formatos.
            </Vazio>
          ) : (
            <div className="flex flex-col gap-[18px]">
              {modulos?.map((m) => (
                <article key={m.id} className="flex flex-col gap-[9px]">
                  <div className="flex items-baseline justify-between gap-3">
                    <Link
                      href={`/modulos#${m.id}`}
                      className="text-[15px] text-text no-underline hover:text-accent"
                    >
                      {m.nome}
                    </Link>
                  </div>
                  <Barra
                    dominadas={m.dominadas}
                    comErro={m.com_erro}
                    total={m.questoes}
                  />
                  <div className="tnum text-[12px] text-neutral-500">
                    {plural(m.questoes, "questão", "questões")} ·{" "}
                    {plural(m.topicos.length, "tópico", "tópicos")} ·{" "}
                    {m.dominadas} dominadas · {m.com_erro} com erro
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>

        <section>
          <h2 className="mb-4 mt-0 text-[20px]">Como o simulado cresce</h2>
          <div className="flex flex-col gap-[10px] text-[13.5px] text-muted">
            <p className="m-0">
              <strong className="font-medium text-text">Estudou um tópico</strong> — ele
              entra no simulado, e a matéria dele entra com os itens da prova: 20 de
              Português, 10 de RLM, 10 de Inglês, 30 de Office e IA, 50 de específicos.
            </p>
            <p className="m-0">
              <strong className="font-medium text-text">Mais tópicos da matéria</strong> —
              os itens se dividem entre eles pelo peso da Quadrix. Todas as matérias
              estudadas: a prova completa, 120 itens.
            </p>
            <p className="m-0">
              <strong className="font-medium text-text">Errou</strong> — a questão volta no
              próximo simulado (até 30% dos itens do tópico). Acabaram as questões de
              prova: entram inéditas no padrão Quadrix, só do que o edital cobra.
            </p>
            <p className="m-0 mt-1 text-[12.5px] text-neutral-500">
              Nota da banca: certo +1, errado −1, branco 0. O desempenho semanal por
              tópico fica na tela do simulado.
            </p>
          </div>
        </section>
      </div>
    </div>
  );
}
