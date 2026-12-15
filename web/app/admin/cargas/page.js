"use client";

import { useCallback, useEffect, useState } from "react";
import Shell from "../../Shell";
import { api, fmt } from "@/lib/api";

const dt = (v) => (v ? new Date(v).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : "—");
const SIT = { ok: ["Bom", "em dia"], erro: ["Crítico", "erro na última tentativa"], "sem carga": ["Atenção", "ainda sem carga"] };

function comp(f) {
  if (!f.competencia) return "—";
  if (f.periodicidade === "bimestral") return `${Number(f.competencia.slice(4))}º bim/${f.competencia.slice(0, 4)}`;
  return fmt.comp(f.competencia);
}

function Cargas() {
  const [d, setD] = useState(null);
  const [erro, setErro] = useState(null);
  const [aviso, setAviso] = useState(null);

  const carregar = useCallback(() => api("/api/v1/admin/cargas").then(setD).catch((e) => setErro(e.message)), []);
  useEffect(() => {
    carregar();
    const t = setInterval(carregar, 15000);
    return () => clearInterval(t);
  }, [carregar]);

  async function coletar(fonte) {
    setErro(null);
    try {
      await api("/api/v1/admin/coletar", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ fonte }) });
      setAviso(`Coleta ${fonte ? `de ${fonte}` : "de todas as fontes"} iniciada.`);
      carregar();
    } catch (e) {
      setErro(e.message);
    }
  }

  if (!d) return erro ? <div className="erro">{erro}</div> : <div className="vazio">Carregando…</div>;

  return (
    <>
      <div className="barra" style={{ justifyContent: "space-between" }}>
        <div>
          <h1>Cargas de dados</h1>
          <div className="sub">Cada fonte é verificada todo dia às 02h e só é recarregada quando publica algo novo. Alertas recalculados às 05h. Próxima coleta: {dt(d.proxima_coleta)}.</div>
        </div>
        <button disabled={d.coleta_em_andamento} onClick={() => coletar(null)}>{d.coleta_em_andamento ? "Coleta em andamento…" : "Coletar tudo agora"}</button>
      </div>
      {aviso && <div className="card" style={{ marginBottom: 14, borderColor: "var(--accent)" }}>{aviso}</div>}
      {erro && <div className="erro" style={{ marginBottom: 14 }}>{erro}</div>}

      <table>
        <thead><tr><th>Fonte</th><th>Periodicidade</th><th>Competência carregada</th><th>Última carga</th><th>Última verificação</th><th>Situação</th><th></th></tr></thead>
        <tbody>{d.fontes.map((f) => (
          <tr key={f.codigo}>
            <td><strong>{f.nome}</strong><div style={{ fontSize: 12 }}>{f.url_referencia && <a href={f.url_referencia.replace(/^ftp:/, "https:")} target="_blank" rel="noreferrer">{f.url_referencia}</a>}</div>
              {f.modo === "arquivo" && <div style={{ fontSize: 12, color: "var(--muted)" }}>entrada por arquivo</div>}</td>
            <td>{f.periodicidade === "diaria" ? "diária" : f.periodicidade}<div style={{ fontSize: 12, color: "var(--muted)" }}>{f.defasagem_esperada}</div></td>
            <td>{comp(f)}{f.status_competencia && f.status_competencia !== "completa" && <div style={{ fontSize: 12, color: "var(--muted)" }}>{f.status_competencia}</div>}</td>
            <td>{dt(f.ultima_carga)}{f.linhas != null && <div style={{ fontSize: 12, color: "var(--muted)" }}>{fmt.num(f.linhas)} linhas</div>}</td>
            <td>{dt(f.ultima_verificacao_ok)}</td>
            <td><span className={`tag ${SIT[f.situacao][0]}`}>{SIT[f.situacao][1]}</span>
              {f.situacao === "erro" && <div style={{ fontSize: 12, color: "var(--crit)", maxWidth: 260 }}>{f.ultimo_erro}</div>}</td>
            <td><button className="sec" disabled={d.coleta_em_andamento} onClick={() => coletar(f.codigo)}>Coletar</button></td>
          </tr>
        ))}</tbody>
      </table>

      <h2>Últimas execuções</h2>
      <table>
        <thead><tr><th>Quando</th><th>Fonte</th><th>Etapa</th><th>Escopo</th><th>Competência</th><th>Resultado</th><th className="n">Linhas</th><th>Mensagem</th></tr></thead>
        <tbody>{d.execucoes.map((e) => (
          <tr key={e.id}><td>{dt(e.finalizado_em)}</td><td>{e.fonte}</td><td>{e.etapa}</td><td>{e.escopo}</td><td>{e.competencia || "—"}</td>
            <td>{e.status}</td><td className="n">{e.linhas}</td><td style={{ fontSize: 12 }}>{e.mensagem}</td></tr>
        ))}</tbody>
      </table>
    </>
  );
}

export default function Page() {
  return <Shell perfil="admin"><Cargas /></Shell>;
}
