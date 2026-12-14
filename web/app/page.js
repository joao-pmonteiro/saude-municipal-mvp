"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import Shell from "./Shell";
import { api, fmt } from "@/lib/api";

function Carteira() {
  const [dados, setDados] = useState(null);
  const [erro, setErro] = useState(null);

  useEffect(() => {
    api("/api/v1/municipios").then(setDados).catch((e) => setErro(e.message));
  }, []);

  if (erro) return <div className="erro">{erro}</div>;
  if (!dados) return <div className="vazio">Carregando…</div>;

  const total = dados.reduce((s, m) => s + (m.valor_risco || 0), 0);
  const criticos = dados.reduce((s, m) => s + (m.alertas_criticos || 0), 0);

  return (
    <>
      <h1>Carteira de municípios</h1>
      <div className="sub">Ordenada pelo valor em risco dos alertas abertos.</div>
      <div className="grid">
        <div className="card kpi"><div className="rot">Municípios</div><div className="val">{dados.length}</div></div>
        <div className="card kpi"><div className="rot">Valor em risco</div><div className="val">{fmt.brl(total)}</div></div>
        <div className="card kpi"><div className="rot">Alertas críticos</div><div className="val">{criticos}</div></div>
      </div>
      <h2>Municípios</h2>
      <table>
        <thead>
          <tr>
            <th>Município</th><th className="n">Índice</th><th className="n">Valor em risco</th>
            <th className="n">Não recebido APS</th><th className="n">Teto MAC</th><th className="n">SIOPS</th>
            <th className="n">Repasses 12 meses</th><th className="n">Alertas</th>
          </tr>
        </thead>
        <tbody>
          {dados.map((m) => (
            <tr key={m.ibge6}>
              <td><Link href={`/municipios/${m.ibge6}`}>{m.nome} - {m.uf}</Link></td>
              <td className="n">{m.indice ?? "—"} <span className={`tag ${m.classe}`}>{m.classe}</span></td>
              <td className="n">{fmt.brl(m.valor_risco)}</td>
              <td className="n">{fmt.brl(m.nao_recebido_aps)}</td>
              <td className="n">{fmt.pct(m.execucao_mac_pct)}</td>
              <td className="n">{fmt.pct(m.siops_pct)}</td>
              <td className="n">{fmt.brl(m.fns_12m)}</td>
              <td className="n">{m.alertas_abertos} {m.alertas_criticos > 0 && <span className="tag critica">{m.alertas_criticos} crít.</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

export default function Page() {
  return <Shell><Carteira /></Shell>;
}
