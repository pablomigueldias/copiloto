"use client";

import { useCallback, useEffect, useState } from "react";

import { Aviso } from "@/components/Dialogo";
import { Cabecalho, Vazio } from "@/components/ui";
import { api } from "@/lib/api";
import { useAvisos } from "@/lib/avisos";
import { abrirPainel } from "@/lib/janelaVaga";
import type { Plataforma } from "@/lib/tipos";

export default function PaginaPlataformas() {
  const [plataformas, setPlataformas] = useState<Plataforma[] | null>(null);
  const [nome, setNome] = useState("");
  const [link, setLink] = useState("");
  const { aviso, falhou, fechar } = useAvisos();

  const carregar = useCallback(
    () => api.plataformas().then(setPlataformas).catch((e) => falhou("Não carreguei a lista", e)),
    [falhou],
  );
  useEffect(() => {
    void carregar();
    // Volto do painel com a plataforma já marcada em dia.
    const aoVoltar = () => void carregar();
    window.addEventListener("focus", aoVoltar);
    return () => window.removeEventListener("focus", aoVoltar);
  }, [carregar]);

  const guardar = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.criarPlataforma({ nome: nome.trim(), link: link.trim() });
      setNome("");
      setLink("");
      await carregar();
    } catch (erro) {
      falhou("Não guardei", erro);
    }
  };

  const atrasadas = (plataformas ?? []).filter((p) => p.desatualizada);

  return (
    <div className="mx-auto max-w-[900px] px-5 py-9">
      <Cabecalho>candidaturas</Cabecalho>
      <h1 className="m-0 mb-3 text-[30px]">Plataformas de emprego</h1>
      <p className="m-0 mb-6 max-w-[62ch] text-[15px] text-muted">
        Os sites onde você tem cadastro. Quando o seu perfil mudar, eles aparecem como
        desatualizados.
      </p>

      <form onSubmit={(e) => void guardar(e)} className="mb-7 flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-[13px]">
          Nome
          <input className="input" value={nome} onChange={(e) => setNome(e.target.value)} required />
        </label>
        <label className="flex min-w-[260px] flex-1 flex-col gap-1 text-[13px]">
          Link do seu cadastro
          <input
            className="input"
            type="url"
            placeholder="https://"
            value={link}
            onChange={(e) => setLink(e.target.value)}
            required
          />
        </label>
        <button type="submit" className="btn btn-secondary">Guardar</button>
      </form>

      {atrasadas.length > 0 && (
        <button
          type="button"
          className="btn btn-primary mb-5"
          onClick={() => abrirPainel({ plataforma: atrasadas[0].id })}
        >
          Atualizar as plataformas ({atrasadas.length})
        </button>
      )}
      {plataformas?.length === 0 && (
        <Vazio titulo="Nenhuma plataforma ainda">Guarde acima o link do seu cadastro em cada site.</Vazio>
      )}
      <ul className="m-0 flex list-none flex-col gap-3 p-0">
        {plataformas?.map((p) => (
          <li key={p.id} className="card flex flex-wrap items-center gap-3">
            <div className="min-w-0 flex-1">
              <div className="text-[15px]">{p.nome}</div>
              <div className="truncate text-[12px] text-neutral-500">{p.link}</div>
            </div>
            <span className={`tag ${p.desatualizada ? "tag-outline" : "tag-neutral"}`}>
              {p.desatualizada ? "desatualizada" : "em dia"}
            </span>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => abrirPainel({ plataforma: p.id })}
            >
              Atualizar
            </button>
            <button
              type="button"
              className="btn btn-ghost"
              aria-label={`Tirar ${p.nome} da lista`}
              onClick={() =>
                void api.apagarPlataforma(p.id).then(carregar).catch((e) => falhou("Não tirei", e))
              }
            >
              Tirar
            </button>
          </li>
        ))}
      </ul>
      {aviso && <Aviso texto={aviso.texto} erro={aviso.erro} onFechar={fechar} />}
    </div>
  );
}
