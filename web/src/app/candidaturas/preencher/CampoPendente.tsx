"use client";

import { useState } from "react";

import { api } from "@/lib/api";
import type { CampoFormulario, EstadoFormulario } from "@/lib/tipos";

/** Um campo que depende de mim: responder, confirmar ou trocar. */
export function CampoPendente({
  campo,
  arquivos,
  onEstado,
  onErro,
}: {
  campo: CampoFormulario;
  arquivos: { valor: string; nome: string }[];
  onEstado: (e: EstadoFormulario) => void;
  onErro: (msg: string, e?: unknown) => void;
}) {
  const [valor, setValor] = useState(campo.valor);
  const [guardar, setGuardar] = useState(
    // Texto longo costuma falar da empresa: só vira padrão se eu marcar.
    campo.chave === "pergunta" && campo.tipo !== "textarea",
  );
  const [fazendo, setFazendo] = useState<"escrever" | "rascunho" | null>(null);
  const [avisos, setAvisos] = useState<string[]>(campo.avisos);

  const arquivo = campo.tipo === "file";
  const escolha = arquivo
    ? arquivos
    : campo.opcoes.map((o) => ({
        valor: o,
        nome:
          campo.tipo !== "checkbox" ? o : o === "Sim" ? "Marcar a caixa" : "Deixar desmarcada",
      }));
  const aberta = campo.chave === "aberta" || campo.tipo === "textarea";
  const podeGuardar = !arquivo && !["aberta", "salario"].includes(campo.chave);
  // Campo de várias escolhas: o valor é "Python | SQL".
  const marcadas = valor.split(" | ").filter(Boolean);
  const idCampo = `campo-${campo.id}`;

  const escrever = async () => {
    setFazendo("escrever");
    try {
      onEstado(await api.responderCampo(campo.id, valor, podeGuardar && guardar));
    } catch (e) {
      onErro("Não preenchi", e);
    } finally {
      setFazendo(null);
    }
  };

  const rascunhar = async () => {
    setFazendo("rascunho");
    try {
      const r = await api.rascunharCampo(campo.id);
      setValor(r.texto);
      setAvisos(r.avisos);
    } catch (e) {
      onErro("Não consegui rascunhar", e);
    } finally {
      setFazendo(null);
    }
  };

  return (
    <div className="card flex flex-col gap-2">
      <label htmlFor={idCampo} className="text-[14px]">
        {campo.rotulo || "Campo sem nome"}
        {campo.obrigatorio && <span className="text-accent"> *</span>}
      </label>
      {campo.situacao === "diferente" && (
        <p className="m-0 text-[12.5px] text-neutral-400">No site está: {campo.atual}</p>
      )}
      {campo.situacao === "falhou" && (
        <p className="m-0 text-[12.5px] text-accent-300">
          {campo.avisos.join(" ") ||
            "O campo não aceitou. Escolha outra opção ou preencha na janela."}
        </p>
      )}
      {campo.tipo === "varios" && campo.opcoes.length > 0 ? (
        <div
          id={idCampo}
          role="group"
          aria-label={campo.rotulo}
          className="flex max-h-[220px] flex-col gap-1 overflow-y-auto"
        >
          {campo.opcoes.map((o) => (
            <label key={o} className="flex items-center gap-2 text-[13px]">
              <input
                type="checkbox"
                checked={marcadas.includes(o)}
                onChange={(e) =>
                  setValor(
                    (e.target.checked
                      ? [...marcadas, o]
                      : marcadas.filter((m) => m !== o)
                    ).join(" | "),
                  )
                }
              />
              {o}
            </label>
          ))}
        </div>
      ) : escolha.length > 0 ? (
        <select
          id={idCampo}
          className="input"
          value={valor}
          onChange={(e) => setValor(e.target.value)}
        >
          <option value="">Escolha…</option>
          {escolha.map((o) => (
            <option key={o.valor} value={o.valor}>
              {o.nome}
            </option>
          ))}
        </select>
      ) : aberta ? (
        <textarea
          id={idCampo}
          className="input min-h-[110px]"
          value={valor}
          onChange={(e) => setValor(e.target.value)}
        />
      ) : (
        <input
          id={idCampo}
          className="input"
          type={campo.tipo === "date" ? "date" : campo.tipo === "month" ? "month" : "text"}
          value={valor}
          onChange={(e) => setValor(e.target.value)}
        />
      )}
      {avisos.filter((a) => !campo.avisos.includes(a) || campo.situacao !== "falhou").map((a) => (
        <p key={a} className="m-0 text-[12.5px] text-accent-300">
          Confira antes de usar: {a}
        </p>
      ))}
      {valor.includes("{{FALTA") && (
        <p className="m-0 text-[12.5px] text-accent-300">Complete o que está entre chaves.</p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          className="btn btn-primary"
          disabled={!valor.trim() || valor.includes("{{FALTA") || fazendo !== null}
          onClick={() => void escrever()}
        >
          {fazendo === "escrever"
            ? "Preenchendo…"
            : ["diferente", "conferir"].includes(campo.situacao) ? "Trocar no site" : "Preencher"}
        </button>
        {aberta && (
          <button
            type="button"
            className="btn btn-secondary"
            disabled={fazendo !== null}
            onClick={() => void rascunhar()}
          >
            {fazendo === "rascunho" ? "Escrevendo…" : campo.situacao === "conferir" ? "Escrever outra" : "Rascunhar com o Claude"}
          </button>
        )}
        {podeGuardar && (
          <label className="flex items-center gap-2 text-[12.5px] text-neutral-400">
            <input
              type="checkbox"
              checked={guardar}
              onChange={(e) => setGuardar(e.target.checked)}
            />
            usar nas próximas vagas
          </label>
        )}
      </div>
    </div>
  );
}
