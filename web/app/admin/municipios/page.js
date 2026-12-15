"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import Shell from "../../Shell";
import { api, fmt } from "@/lib/api";

function Municipios() {
  const [carteira, setCarteira] = useState(null);
  const [q, setQ] = useState("");
  const [achados, setAchados] = useState([]);
  const [aviso, setAviso] = useState(null);
  const [erro, setErro] = useState(null);

  const carregar = useCallback(() => api("/api/v1/municipios").then(setCarteira).catch((e) => setErro(e.message)), []);
  useEffect(() => { carregar(); }, [carregar]);

  useEffect(() => {
    if (q.trim().length < 2) return setAchados([]);
    const t = setTimeout(() => api(`/api/v1/ibge/municipios?q=${encodeURIComponent(q)}`).then(setAchados).catch(() => {}), 250);
    return () => clearTimeout(t);
  }, [q]);

  async function acao(fn) {
    setErro(null);
    setAviso(null);
    try {
      await fn();
      carregar();
    } catch (e) {
      setErro(e.message);
    }
  }

  const naCarteira = new Set((carteira || []).map((m) => m.ibge6));

  return (
    <>
      <h1>Municípios acompanhados</h1>
      <div className="sub">Busque pelo nome ou pelo código IBGE. Ao adicionar, a coleta dos dados do município começa na hora e depois segue a rotina diária.</div>
      <div className="card" style={{ marginBottom: 16 }}>
        <input style={{ width: "100%" }} placeholder="nome do município ou código IBGE" value={q} onChange={(e) => setQ(e.target.value)} />
        {achados.length > 0 && (
          <table style={{ marginTop: 10 }}>
            <tbody>{achados.map((m) => (
              <tr key={m.ibge6}>
                <td>{m.nome} - {m.uf}</td><td>IBGE {m.ibge7}</td><td className="n">{fmt.num(m.populacao)} hab.</td>
                <td>{naCarteira.has(m.ibge6) ? "já acompanhado" : (
                  <button onClick={() => acao(async () => {
                    await api("/api/v1/carteira", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ibge: m.ibge6 }) });
                    setAviso(`${m.nome} - ${m.uf} adicionado. A coleta dos dados começou; acompanhe em Cargas de dados.`);
                    setQ("");
                  })}>Adicionar</button>
                )}</td>
              </tr>
            ))}</tbody>
          </table>
        )}
        {q.trim().length >= 2 && achados.length === 0 && (
          <div className="sub" style={{ margin: "10px 0 0" }}>Nenhum município encontrado. Se a lista do IBGE ainda não foi carregada, rode a carga "IBGE" em Cargas de dados.</div>
        )}
      </div>
      {aviso && <div className="card" style={{ marginBottom: 14, borderColor: "var(--accent)" }}>{aviso}</div>}
      {erro && <div className="erro" style={{ marginBottom: 14 }}>{erro}</div>}
      {!carteira ? <div className="vazio">Carregando…</div> : (
        <table>
          <thead><tr><th>Município</th><th>IBGE</th><th className="n">População</th><th></th></tr></thead>
          <tbody>{carteira.map((m) => (
            <tr key={m.ibge6}>
              <td><Link href={`/municipios/${m.ibge6}`}>{m.nome} - {m.uf}</Link></td><td>{m.ibge6}</td>
              <td className="n">{fmt.num(m.populacao)}</td>
              <td><button className="sec" onClick={() => {
                if (window.confirm(`Parar de acompanhar ${m.nome}? Os dados públicos já carregados continuam no banco.`))
                  acao(() => api(`/api/v1/carteira/${m.ibge6}`, { method: "DELETE" }));
              }}>Remover</button></td>
            </tr>
          ))}</tbody>
        </table>
      )}
    </>
  );
}

export default function Page() {
  return <Shell perfil="admin"><Municipios /></Shell>;
}
