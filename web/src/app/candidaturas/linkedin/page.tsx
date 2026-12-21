"use client";

import Link from "next/link";
import { useState } from "react";

import { Aviso } from "@/components/Dialogo";
import { Cabecalho } from "@/components/ui";
import { api } from "@/lib/api";
import { useAvisos } from "@/lib/avisos";
import type { AvaliacaoLinkedin, PerfilLinkedin } from "@/lib/tipos";

const VAZIO: PerfilLinkedin = {
  titulo: "",
  sobre: "",
  cargo_atual: "",
  historico: "",
  foco: "vaga",
  destaques: 0,
  recomendacoes: 0,
  ativo: false,
  banner: false,
  foto: false,
  competencias: false,
  contato: false,
};

const TEXTOS = [
  { campo: "titulo", rotulo: "Título (a frase embaixo do nome)", altura: "min-h-[60px]" },
  { campo: "sobre", rotulo: "Sobre", altura: "min-h-[150px]" },
  { campo: "cargo_atual", rotulo: "Experiência atual", altura: "min-h-[110px]" },
  { campo: "historico", rotulo: "Experiências anteriores", altura: "min-h-[110px]" },
] as const;

const MARCAS = [
  { campo: "ativo", rotulo: "Publiquei ou comentei nos últimos 7 dias" },
  { campo: "banner", rotulo: "Banner próprio, com o que eu faço" },
  { campo: "foto", rotulo: "Foto recente, com o rosto bem visível" },
  { campo: "competencias", rotulo: "As 3 primeiras competências são as que eu quero vender" },
  { campo: "contato", rotulo: "URL personalizada e contato que funciona" },
] as const;

const CONTAGENS = [
  { campo: "destaques", rotulo: "Itens em Destaques" },
  { campo: "recomendacoes", rotulo: "Recomendações nos últimos 2 anos" },
] as const;

export default function PaginaLinkedin() {
  const [form, setForm] = useState<PerfilLinkedin>(VAZIO);
  const [resultado, setResultado] = useState<AvaliacaoLinkedin | null>(null);
  const [avaliando, setAvaliando] = useState(false);
  const { aviso, ok, falhou, fechar } = useAvisos();

  const mudar = <K extends keyof PerfilLinkedin>(campo: K, valor: PerfilLinkedin[K]) =>
    setForm((f) => ({ ...f, [campo]: valor }));

  const curto = (form.titulo + form.sobre + form.cargo_atual).trim().length < 20;

  const avaliar = async () => {
    setAvaliando(true);
    try {
      setResultado(await api.avaliarLinkedin(form));
    } catch (e) {
      falhou("Não consegui avaliar", e);
    } finally {
      setAvaliando(false);
    }
  };

  const copiar = async (texto: string) => {
    try {
      await navigator.clipboard.writeText(texto);
      ok("Copiado. Cole no LinkedIn");
    } catch (e) {
      falhou("O navegador não deixou copiar", e);
    }
  };

  const rotulo = "card-kicker mb-[5px] block text-neutral-400";

  return (
    <div className="max-w-[1180px] px-[clamp(24px,4vw,56px)] pb-14 pt-[34px]">
      <Cabecalho>Candidaturas · LinkedIn</Cabecalho>
      <h1 className="m-0 mb-3 text-[clamp(32px,3.6vw,42px)]">Nota do meu LinkedIn</h1>
      <p className="m-0 mb-7 max-w-[62ch] text-[15px] text-muted">
        Cole o perfil e marque o que já tem. A nota vai até 100, e a reescrita usa só fatos que
        estão aqui ou no Perfil Mestre. Nada é gravado nem publicado.{" "}
        <Link href="/candidaturas">Voltar às candidaturas</Link>
      </p>

      <div className="grid grid-cols-1 items-start gap-[clamp(28px,4vw,56px)] lg:grid-cols-2">
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            void avaliar();
          }}
        >
          <label>
            <span className={rotulo}>Quem eu quero convencer</span>
            <select
              className="input"
              value={form.foco}
              onChange={(e) => mudar("foco", e.target.value as PerfilLinkedin["foco"])}
            >
              <option value="vaga">recrutador (quero uma vaga)</option>
              <option value="cliente">cliente (quero vender serviço)</option>
            </select>
          </label>
          {TEXTOS.map((t) => (
            <label key={t.campo}>
              <span className={rotulo}>{t.rotulo}</span>
              <textarea
                className={`input resize-y text-[13.5px] ${t.altura}`}
                value={form[t.campo]}
                onChange={(e) => mudar(t.campo, e.target.value)}
              />
            </label>
          ))}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {CONTAGENS.map((c) => (
              <label key={c.campo}>
                <span className={rotulo}>{c.rotulo}</span>
                <input
                  type="number"
                  min={0}
                  max={100}
                  className="input"
                  value={form[c.campo]}
                  onChange={(e) => mudar(c.campo, Math.max(0, Math.trunc(Number(e.target.value) || 0)))}
                />
              </label>
            ))}
          </div>
          <div className="flex flex-col gap-2">
            {MARCAS.map((m) => (
              <label key={m.campo} className="flex items-center gap-2 text-[14px]">
                <input
                  type="checkbox"
                  checked={form[m.campo]}
                  onChange={(e) => mudar(m.campo, e.target.checked)}
                />
                {m.rotulo}
              </label>
            ))}
          </div>
          <button type="submit" className="btn btn-primary self-start" disabled={avaliando || curto}>
            {avaliando ? "avaliando… pode levar um minuto" : "Avaliar"}
          </button>
        </form>

        <div className="flex flex-col gap-5" aria-live="polite">
          {!resultado && (
            <p className="m-0 text-[14px] text-muted">A nota e os textos novos aparecem aqui.</p>
          )}
          {resultado && (
            <>
              <div className="tnum font-heading text-[42px] font-medium leading-none">
                {resultado.total}
                <span className="text-[18px] text-neutral-500">/100</span>
              </div>
              {!resultado.usou_perfil_mestre && (
                <p className="m-0 text-[13px] text-neutral-500">
                  Sem Perfil Mestre no banco: usei só o que você colou.
                </p>
              )}
              <div className="card flex flex-col gap-3">
                <span className="card-kicker">O que consertar primeiro</span>
                {resultado.notas.map((n) => (
                  <div key={n.id}>
                    <div className="flex items-baseline gap-3 text-[14px]">
                      <span>{n.rotulo}</span>
                      <span className="tnum ml-auto text-neutral-400">
                        {n.pontos}/{n.maximo}
                      </span>
                    </div>
                    {n.motivo && (
                      <p className="m-0 text-[12.5px] leading-[1.5] text-neutral-500">{n.motivo}</p>
                    )}
                  </div>
                ))}
              </div>
              {resultado.reescritas.map((r, i) => (
                <div key={i} className="card flex flex-col gap-2">
                  <div className="flex items-baseline gap-3">
                    <span className="card-kicker">{r.rotulo}</span>
                    <span className="tnum ml-auto text-[11.5px] text-neutral-500">
                      {r.texto.length} caracteres
                    </span>
                  </div>
                  <p className="m-0 whitespace-pre-wrap text-[13.5px] leading-[1.6]">{r.texto}</p>
                  {r.avisos.length > 0 && (
                    <p className="m-0 text-[12.5px] text-accent-300">
                      Confira antes de usar: {r.avisos.join("; ")}
                    </p>
                  )}
                  {r.faltas > 0 && (
                    <p className="m-0 text-[12.5px] text-accent-300">
                      Preencha o que está entre chaves antes de colar.
                    </p>
                  )}
                  <button
                    type="button"
                    className="btn btn-secondary self-start"
                    onClick={() => void copiar(r.texto)}
                  >
                    copiar
                  </button>
                </div>
              ))}
            </>
          )}
        </div>
      </div>
      {aviso && <Aviso texto={aviso.texto} erro={aviso.erro} onFechar={fechar} />}
    </div>
  );
}
