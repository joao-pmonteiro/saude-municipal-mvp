"use client";

import { fmt } from "@/lib/api";

const STATUS = { consolidando: "em consolidação", parcial: "parcial", preliminar: "preliminar" };

export function Kpi({ rotulo, valor, detalhe }) {
  return (
    <div className="card kpi">
      <div className="rot">{rotulo}</div>
      <div className="val">{valor}</div>
      {detalhe && <div className="det">{detalhe}</div>}
    </div>
  );
}

export function Indice({ indice }) {
  return (
    <div className="card">
      <div className="kpi">
        <div className="rot">Índice de gestão (0 a 1000)</div>
        <div className="val">{indice.nota ?? "—"} <span className={`tag ${indice.classe}`}>{indice.classe}</span></div>
      </div>
      <div style={{ marginTop: 10 }}>
        {indice.dimensoes.map((d) => (
          <div className="dim" key={d.dimensao} title={d.regra}>
            <span>{d.dimensao}</span>
            <span className="trilho"><span style={{ width: d.pontos == null ? 0 : `${(d.pontos / d.peso) * 100}%` }} /></span>
            <span style={{ textAlign: "right" }}>{d.pontos == null ? "sem dado" : `${d.pontos}/${d.peso}`}</span>
          </div>
        ))}
      </div>
      <div className="det" style={{ marginTop: 8, fontSize: 12, color: "var(--muted)" }}>{indice.observacao} Passe o mouse em cada dimensão para ver a regra.</div>
    </div>
  );
}

/** Barras simples dos repasses por mês, desenhadas em SVG. */
export function SerieBarras({ serie }) {
  if (!serie?.length) return <div className="vazio">Sem repasses carregados.</div>;
  const max = Math.max(...serie.map((s) => s.valor || 0)) || 1;
  const w = 760, h = 110, gap = 6, bw = (w - 40) / serie.length - gap;
  return (
    <div className="card">
      <svg viewBox={`0 0 ${w} ${h + 30}`} width="100%" role="img" aria-label="Repasses federais por mês">
        {serie.map((s, i) => {
          const bh = ((s.valor || 0) / max) * h;
          const x = 30 + i * (bw + gap);
          return (
            <g key={s.competencia}>
              <rect x={x} y={h - bh} width={bw} height={bh} rx="3" fill="var(--accent)" opacity={i === serie.length - 1 ? 1 : 0.55}>
                <title>{`${fmt.comp(s.competencia)}: ${fmt.brl(s.valor)}`}</title>
              </rect>
              <text x={x + bw / 2} y={h + 18} textAnchor="middle" fontSize="11" fill="var(--muted)">{fmt.comp(s.competencia).slice(0, 3)}</text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export function Competencias({ lista }) {
  return (
    <div className="rodape">
      <strong>Competência por fonte:</strong>
      {lista.map((c) => (
        <span key={c.fonte} title={c.nome}>
          {c.nome.split(" — ")[0]}: {c.periodicidade === "bimestral" && c.competencia ? `${Number(c.competencia.slice(4))}º bim/${c.competencia.slice(0, 4)}` : fmt.comp(c.competencia)}{c.status && c.status !== "completa" ? ` (${STATUS[c.status] || c.status})` : ""}
        </span>
      ))}
    </div>
  );
}
