"use client";

import { use, useEffect, useState } from "react";
import { Competencias, Indice, Kpi, SerieBarras } from "../../Componentes";
import { fmt } from "@/lib/api";

/** Painel de transparência para conselheiros: sem login, sem detalhe por equipe. */
export default function Page({ params }) {
  const { token } = use(params);
  const [d, setD] = useState(null);
  const [erro, setErro] = useState(null);

  useEffect(() => {
    fetch(`/api/public/${token}`)
      .then((r) => r.json())
      .then((b) => (b.success ? setD(b.data) : setErro("Link inválido ou revogado.")))
      .catch(() => setErro("Link inválido ou revogado."));
  }, [token]);

  if (erro) return <main><div className="erro">{erro}</div></main>;
  if (!d) return <main><div className="vazio">Carregando…</div></main>;
  const m = d.municipio;

  return (
    <main>
      <h1>Boletim de saúde — {m.nome} - {m.uf}</h1>
      <div className="sub">Painel de transparência com dados públicos do SUS, atualizado diariamente.</div>
      <div className="grid">
        <Kpi rotulo="Aplicado em saúde (SIOPS)" valor={fmt.pct(d.siops.aplicado_pct)} detalhe={d.siops.ano ? `${d.siops.bimestre}º bimestre de ${d.siops.ano} · mínimo legal 15%` : ""} />
        <Kpi rotulo="Repasses federais 12 meses" valor={fmt.brl(d.fns.ultimos_12m)} />
        <Kpi rotulo="Captação na Atenção Primária" valor={fmt.pct(d.aps.captacao_pct)} detalhe={`parcela ${fmt.comp(d.aps.competencia)}`} />
        <Kpi rotulo="Execução do teto MAC" valor={fmt.pct(d.mac.execucao_pct)} detalhe={fmt.comp(d.mac.competencia)} />
      </div>
      <div style={{ marginTop: 14 }}><Indice indice={d.indice} /></div>
      <h2>Repasses federais por mês</h2>
      <SerieBarras serie={d.serie_fns} />
      <Competencias lista={d.competencias} />
    </main>
  );
}
