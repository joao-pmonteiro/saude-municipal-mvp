"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import Shell, { useUsuario } from "../Shell";
import { api, fmt, SEVERIDADE } from "@/lib/api";

function Alertas() {
  const usuario = useUsuario();
  const podeResolver = usuario?.perfil !== "leitor";
  const [lista, setLista] = useState(null);
  const [sev, setSev] = useState("");
  const [status, setStatus] = useState("novo");
  const [erro, setErro] = useState(null);

  const carregar = useCallback(() => {
    const q = new URLSearchParams({ status, ...(sev ? { severidade: sev } : {}) });
    api(`/api/v1/alertas?${q}`).then(setLista).catch((e) => setErro(e.message));
  }, [sev, status]);

  useEffect(() => { carregar(); }, [carregar]);

  async function resolver(id) {
    await api(`/api/v1/alertas/${id}/resolver`, { method: "POST" });
    carregar();
  }

  if (erro) return <div className="erro">{erro}</div>;
  const total = (lista || []).reduce((s, a) => s + Number(a.valor_risco || 0), 0);

  return (
    <>
      <h1>Central de alertas</h1>
      <div className="sub">Gerados todo dia às 05h a partir das fontes públicas. Um alerta some sozinho quando o problema deixa de aparecer na fonte.</div>
      <div className="barra">
        <select value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="novo">Abertos</option>
          <option value="resolvido">Resolvidos</option>
        </select>
        <select value={sev} onChange={(e) => setSev(e.target.value)}>
          <option value="">Todas as severidades</option>
          <option value="critica">Crítica</option>
          <option value="alta">Alta</option>
          <option value="media">Média</option>
        </select>
        <span className="sub" style={{ margin: 0 }}>{lista?.length ?? 0} alertas · {fmt.brl(total)} em risco</span>
      </div>
      {!lista ? <div className="vazio">Carregando…</div> : (
        <table>
          <thead><tr><th>Severidade</th><th>Município</th><th>Alerta</th><th className="n">Em risco</th><th>Competência</th><th></th></tr></thead>
          <tbody>
            {lista.map((a) => (
              <tr key={a.id}>
                <td><span className={`tag ${a.severidade}`}>{SEVERIDADE[a.severidade]}</span></td>
                <td><Link href={`/municipios/${a.ibge6}`}>{a.municipio}</Link></td>
                <td><strong>{a.regra} · {a.titulo}</strong><div style={{ fontSize: 13 }}>{a.mensagem}</div>
                  <div style={{ fontSize: 12, color: "var(--muted)" }}>{a.acao}</div></td>
                <td className="n">{fmt.brl(Number(a.valor_risco))}</td>
                <td>{fmt.comp(a.competencia)}</td>
                <td>{a.status === "novo" && podeResolver && <button className="sec" onClick={() => resolver(a.id)}>Resolver</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}

export default function Page() {
  return <Shell><Alertas /></Shell>;
}
