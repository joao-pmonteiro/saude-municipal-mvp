"use client";

import { use, useEffect, useState } from "react";
import Shell, { useUsuario } from "../../Shell";
import { Competencias, Indice, Kpi, SerieBarras } from "../../Componentes";
import { api, baixar, fmt, SEVERIDADE } from "@/lib/api";

function Aps({ ibge6 }) {
  const [d, setD] = useState(null);
  useEffect(() => { api(`/api/v1/municipios/${ibge6}/aps`).then(setD); }, [ibge6]);
  if (!d) return <div className="vazio">Carregando…</div>;
  return (
    <>
      <h2>Pagamento por componente (última parcela)</h2>
      <table>
        <thead><tr><th>Componente</th><th className="n">Pago</th><th className="n">Potencial</th><th className="n">Não recebido</th></tr></thead>
        <tbody>{d.componentes.map((c) => (
          <tr key={c.componente}><td>{c.componente}</td><td className="n">{fmt.brl(c.pago)}</td><td className="n">{fmt.brl(c.potencial)}</td><td className="n">{fmt.brl(Math.max(c.potencial - c.pago, 0))}</td></tr>
        ))}</tbody>
      </table>
      <h2>Reconciliação CNES × pagamento por equipe</h2>
      <table>
        <thead><tr><th>INE</th><th>Tipo</th><th>No CNES</th><th className="n">Pago</th><th className="n">Potencial</th><th>Alertas</th></tr></thead>
        <tbody>{d.equipes.map((e) => (
          <tr key={e.ine}><td>{e.ine}</td><td>{e.tipo}</td><td>{e.no_cnes ? "sim" : "não"}</td>
            <td className="n">{fmt.brl(e.pago)}</td><td className="n">{fmt.brl(e.potencial)}</td><td>{e.alertas || ""}</td></tr>
        ))}</tbody>
      </table>
    </>
  );
}

function Mac({ ibge6 }) {
  const [d, setD] = useState(null);
  useEffect(() => { api(`/api/v1/municipios/${ibge6}/mac`).then(setD); }, [ibge6]);
  if (!d) return <div className="vazio">Carregando…</div>;
  return (
    <>
      <h2>Teto livre × produção (gestão municipal)</h2>
      <table>
        <thead><tr><th>Competência</th><th className="n">Teto livre</th><th className="n">SIA aprovado</th><th className="n">SIH aprovado</th><th className="n">Execução</th><th className="n">AIH rejeitadas</th></tr></thead>
        <tbody>{d.evolucao.map((e) => {
          const prod = (e.sia_aprovado || 0) + (e.sih_aprovado || 0);
          return (<tr key={e.competencia}><td>{fmt.comp(e.competencia)}</td><td className="n">{fmt.brl(e.teto_livre)}</td>
            <td className="n">{fmt.brl(e.sia_aprovado)}</td><td className="n">{fmt.brl(e.sih_aprovado)}</td>
            <td className="n">{e.teto_livre ? fmt.pct((prod / e.teto_livre) * 100) : "—"}</td><td className="n">{e.aih_rejeitadas ?? 0}</td></tr>);
        })}</tbody>
      </table>
      <h2>Glosa ambulatorial por estabelecimento (última competência)</h2>
      <table>
        <thead><tr><th>CNES</th><th className="n">Apresentado</th><th className="n">Aprovado</th><th className="n">Glosa</th><th className="n">%</th></tr></thead>
        <tbody>{d.estabelecimentos.map((e) => (
          <tr key={e.cnes}><td>{e.cnes}</td><td className="n">{fmt.brl(e.apresentado)}</td><td className="n">{fmt.brl(e.aprovado)}</td>
            <td className="n">{fmt.brl(e.glosa)}</td><td className="n">{fmt.pct(e.apresentado ? (e.glosa / e.apresentado) * 100 : null)}</td></tr>
        ))}</tbody>
      </table>
    </>
  );
}

function Financeiro({ ibge6 }) {
  const [d, setD] = useState(null);
  useEffect(() => { api(`/api/v1/municipios/${ibge6}/financeiro`).then(setD); }, [ibge6]);
  if (!d) return <div className="vazio">Carregando…</div>;
  const p = d.projecao_siops;
  return (
    <>
      <h2>SIOPS — aplicação em saúde (LC 141)</h2>
      <table>
        <thead><tr><th>Ano</th><th>Bimestre</th><th className="n">% aplicado</th><th className="n">Receita base</th><th className="n">Despesa ASPS</th></tr></thead>
        <tbody>{d.siops.map((s) => (
          <tr key={`${s.ano}${s.bimestre}`}><td>{s.ano}</td><td>{s.bimestre}º</td><td className="n">{fmt.pct(s.valor)}</td>
            <td className="n">{fmt.brl(s.receita_base)}</td><td className="n">{fmt.brl(s.despesa_asps)}</td></tr>
        ))}</tbody>
      </table>
      {p && <p className="sub">Projeção para {p.ano}: {fmt.pct(p.aplicado_projetado_pct)} ({p.metodo}).</p>}
      <h2>Emendas parlamentares (Saúde)</h2>
      <table>
        <thead><tr><th>Emenda</th><th>Autor</th><th>Tipo</th><th className="n">Empenhado</th><th className="n">Pago</th><th>Última movimentação</th></tr></thead>
        <tbody>{d.emendas.map((e) => (
          <tr key={e.codigo}><td>{e.codigo}</td><td>{e.autor}</td><td>{e.tipo}</td><td className="n">{fmt.brl(e.empenhado)}</td>
            <td className="n">{fmt.brl(e.pago)}</td><td>{new Date(e.ultima_mudanca + "T12:00:00").toLocaleDateString("pt-BR")}</td></tr>
        ))}</tbody>
      </table>
    </>
  );
}

function Painel({ ibge6 }) {
  const usuario = useUsuario();
  const podeOperar = usuario?.perfil !== "leitor";
  const [d, setD] = useState(null);
  const [erro, setErro] = useState(null);
  const [aba, setAba] = useState("resumo");
  const [link, setLink] = useState(null);

  useEffect(() => { api(`/api/v1/municipios/${ibge6}/painel`).then(setD).catch((e) => setErro(e.message)); }, [ibge6]);

  if (erro) return <div className="erro">{erro}</div>;
  if (!d) return <div className="vazio">Carregando…</div>;
  const { municipio: m, kpis: k } = d;

  async function gerarLink() {
    const r = await api("/api/v1/tokens-publicos", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ibge6, descricao: "Link para conselheiros" }),
    });
    setLink(`${window.location.origin}${r.url}`);
  }

  return (
    <>
      <div className="barra" style={{ justifyContent: "space-between" }}>
        <div>
          <h1>{m.nome} - {m.uf}</h1>
          <div className="sub">IBGE {m.ibge7} · população {fmt.num(m.populacao)} ({m.populacao_ano ?? "—"})</div>
        </div>
        {podeOperar && <div className="barra">
          <button className="sec" onClick={() => baixar(`/api/v1/municipios/${ibge6}/exportar?formato=xlsx`, `municipio_${ibge6}.xlsx`)}>Exportar Excel</button>
          <button className="sec" onClick={() => baixar(`/api/v1/municipios/${ibge6}/exportar?formato=csv`, `alertas_${ibge6}.csv`)}>CSV</button>
          <button onClick={gerarLink}>Gerar link público</button>
        </div>}
      </div>
      {link && <div className="card" style={{ marginBottom: 14 }}>Link para conselheiros (guarde agora, não será exibido de novo): <a href={link}>{link}</a></div>}

      <div className="tabs">
        {[["resumo", "Resumo"], ["aps", "Atenção Primária"], ["mac", "Média e Alta Complexidade"], ["fin", "Financeiro"]].map(([id, nome]) => (
          <button key={id} className={aba === id ? "ativo" : ""} onClick={() => setAba(id)}>{nome}</button>
        ))}
      </div>

      {aba === "resumo" && (
        <>
          <div className="grid">
            <Kpi rotulo="Valor em risco" valor={fmt.brl(k.alertas.valor_risco)} detalhe={`${k.alertas.abertos} alertas abertos, ${k.alertas.criticos} críticos`} />
            <Kpi rotulo="Não recebido na APS" valor={fmt.brl(k.aps.nao_recebido)} detalhe={`parcela ${fmt.comp(k.aps.competencia)} · captação ${fmt.pct(k.aps.captacao_pct)}`} />
            <Kpi rotulo="Execução do teto MAC livre" valor={fmt.pct(k.mac.execucao_pct)} detalhe={`${fmt.comp(k.mac.competencia)} · glosa SIA ${fmt.pct(k.mac.glosa_pct)}`} />
            <Kpi rotulo="Aplicado em saúde (SIOPS)" valor={fmt.pct(k.siops.aplicado_pct)} detalhe={k.siops.ano ? `${k.siops.bimestre}º bimestre de ${k.siops.ano} · mínimo 15%` : "sem dado"} />
            <Kpi rotulo="Repasses federais 12 meses" valor={fmt.brl(k.fns.ultimos_12m)} detalhe={k.fns.variacao_anual_pct == null ? "variação anual: sem base" : `variação anual ${fmt.pct(k.fns.variacao_anual_pct)}`} />
          </div>
          <div className="grid" style={{ gridTemplateColumns: "1fr 1fr", marginTop: 14 }}>
            <Indice indice={k.indice} />
            <div className="card">
              <div className="kpi"><div className="rot">Ações recomendadas</div></div>
              {d.acoes_recomendadas.length === 0 && <div className="vazio">Nenhum alerta aberto.</div>}
              {d.acoes_recomendadas.map((a) => (
                <div key={a.id} style={{ padding: "10px 0", borderBottom: "1px dashed var(--line)" }}>
                  <span className={`tag ${a.severidade}`}>{SEVERIDADE[a.severidade]}</span> <strong>{a.titulo}</strong>
                  <div style={{ fontSize: 13, marginTop: 4 }}>{a.mensagem}</div>
                  <div style={{ fontSize: 12, color: "var(--muted)", marginTop: 2 }}>{a.acao} · em risco: {fmt.brl(a.valor_risco)}</div>
                </div>
              ))}
            </div>
          </div>
          <h2>Repasses federais por mês</h2>
          <SerieBarras serie={d.serie_fns} />
        </>
      )}
      {aba === "aps" && <Aps ibge6={ibge6} />}
      {aba === "mac" && <Mac ibge6={ibge6} />}
      {aba === "fin" && <Financeiro ibge6={ibge6} />}

      <Competencias lista={d.competencias} />
    </>
  );
}

export default function Page({ params }) {
  const { ibge6 } = use(params);
  return <Shell><Painel ibge6={ibge6} /></Shell>;
}
