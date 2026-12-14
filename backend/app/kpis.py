"""Cálculo dos KPIs do município e do índice de saúde da gestão (0 a 1000).

O índice é metodologia própria deste projeto: 5 dimensões com pesos explícitos,
cada uma com a conta exposta na resposta da API para o usuário auditar.
"""
from __future__ import annotations

from decimal import Decimal


def _f(v) -> float | None:
    if v is None:
        return None
    return float(v) if isinstance(v, Decimal) else v


def competencias(conn, ibge6: str) -> list[dict]:
    """Última competência carregada por fonte (rodapé de transparência)."""
    return conn.execute(
        """
        SELECT f.codigo AS fonte, f.nome, f.periodicidade, cf.competencia, cf.status, cf.extraido_em
        FROM fonte f
        LEFT JOIN LATERAL (
          SELECT competencia, status, extraido_em FROM competencia_fonte c
          WHERE c.fonte = f.codigo
          ORDER BY competencia DESC LIMIT 1) cf ON TRUE
        ORDER BY f.codigo
        """
    ).fetchall()


def kpis(conn, ibge6: str) -> dict:
    q = conn.execute
    aps = q(
        """
        WITH u AS (SELECT max(competencia) c FROM aps_pagamento WHERE ibge6 = %(i)s)
        SELECT u.c AS competencia, sum(valor_pago) pago, sum(valor_potencial) potencial,
               sum(GREATEST(valor_potencial - valor_pago, 0)) nao_recebido
        FROM aps_pagamento p, u WHERE p.ibge6 = %(i)s AND p.competencia = u.c GROUP BY u.c
        """, {"i": ibge6}).fetchone() or {}

    fns = q(
        """
        WITH u AS (SELECT max(competencia) c FROM fns_repasse WHERE ibge6 = %(i)s)
        SELECT u.c AS competencia,
          sum(valor) FILTER (WHERE competencia > to_char(to_date(u.c,'YYYYMM') - interval '12 months','YYYYMM')) ult12,
          sum(valor) FILTER (WHERE competencia <= to_char(to_date(u.c,'YYYYMM') - interval '12 months','YYYYMM')
                             AND competencia > to_char(to_date(u.c,'YYYYMM') - interval '24 months','YYYYMM')) ant12
        FROM fns_repasse, u WHERE ibge6 = %(i)s GROUP BY u.c
        """, {"i": ibge6}).fetchone() or {}

    mac = q(
        """
        WITH prod AS (
          SELECT competencia, sum(v) v FROM (
            SELECT competencia, valor_aprovado v FROM sia_producao WHERE ibge6 = %(i)s AND gestao = 'M' AND financiamento = '06'
            UNION ALL SELECT competencia, valor FROM sih_aih WHERE ibge6 = %(i)s AND gestao = 'M' AND situacao = 'aprovada') x
          GROUP BY competencia),
        glosa AS (SELECT competencia, sum(valor_apresentado) apres, sum(valor_apresentado - valor_aprovado) g
                  FROM sia_producao WHERE ibge6 = %(i)s GROUP BY competencia)
        SELECT p.competencia, p.v producao, t.teto_livre, g.apres, g.g glosa
        FROM prod p JOIN mac_teto t ON t.ibge6 = %(i)s AND t.competencia = p.competencia
        LEFT JOIN glosa g ON g.competencia = p.competencia
        ORDER BY p.competencia DESC LIMIT 1
        """, {"i": ibge6}).fetchone() or {}

    siops = q(
        """SELECT ano, bimestre, valor FROM siops_indicador WHERE ibge6 = %s AND indicador = '3.2'
           ORDER BY ano DESC, bimestre DESC LIMIT 1""", (ibge6,)).fetchone() or {}

    equipes = q(
        """
        WITH u AS (SELECT max(competencia) c FROM cnes_equipe WHERE ibge6 = %(i)s)
        SELECT count(*) total,
               count(*) FILTER (WHERE NOT EXISTS (
                 SELECT 1 FROM alerta a WHERE a.ibge6 = e.ibge6 AND a.entidade = e.ine
                   AND a.status = 'novo' AND a.regra IN ('ALT-001','ALT-003','ALT-004'))) sem_pendencia
        FROM cnes_equipe e, u WHERE e.ibge6 = %(i)s AND e.competencia = u.c AND e.ativa
        """, {"i": ibge6}).fetchone() or {}

    alertas = q(
        """SELECT count(*) abertos, COALESCE(sum(valor_risco), 0) valor_risco,
                  count(*) FILTER (WHERE severidade = 'critica') criticos
           FROM alerta WHERE ibge6 = %s AND status = 'novo'""", (ibge6,)).fetchone()

    pago, potencial = _f(aps.get("pago")), _f(aps.get("potencial"))
    exec_mac = (_f(mac["producao"]) / _f(mac["teto_livre"]) * 100) if mac.get("teto_livre") else None
    var_fns = ((_f(fns["ult12"]) / _f(fns["ant12"]) - 1) * 100) if fns.get("ant12") else None

    resultado = {
        "aps": {"competencia": aps.get("competencia"), "pago": pago, "potencial": potencial,
                "nao_recebido": _f(aps.get("nao_recebido")),
                "captacao_pct": (pago / potencial * 100) if potencial else None},
        "fns": {"competencia": fns.get("competencia"), "ultimos_12m": _f(fns.get("ult12")),
                "variacao_anual_pct": var_fns},
        "mac": {"competencia": mac.get("competencia"), "producao": _f(mac.get("producao")),
                "teto_livre": _f(mac.get("teto_livre")), "execucao_pct": exec_mac,
                "glosa": _f(mac.get("glosa")),
                "glosa_pct": (_f(mac["glosa"]) / _f(mac["apres"]) * 100) if mac.get("apres") else None},
        "siops": {"ano": siops.get("ano"), "bimestre": siops.get("bimestre"),
                  "aplicado_pct": _f(siops.get("valor"))},
        "equipes": {"total": equipes.get("total", 0), "sem_pendencia": equipes.get("sem_pendencia", 0)},
        "alertas": {"abertos": alertas["abertos"], "criticos": alertas["criticos"],
                    "valor_risco": _f(alertas["valor_risco"])},
    }
    resultado["indice"] = indice(resultado)
    return resultado


def _clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def indice(k: dict) -> dict:
    """Índice de 0 a 1000. Dimensão sem dado entra como None e não pontua."""
    dims = []

    cap = k["aps"]["captacao_pct"]
    dims.append(("APS: captação do potencial", 250, None if cap is None else _clamp((cap - 80) / 20),
                 "pago ÷ potencial; 80% ou menos = 0, 100% = máximo"))

    var = k["fns"]["variacao_anual_pct"]
    dims.append(("Repasses federais: variação anual", 150, None if var is None else _clamp((var + 10) / 20),
                 "−10% ou menos = 0, +10% ou mais = máximo"))

    ex = k["mac"]["execucao_pct"]
    gl = k["mac"]["glosa_pct"]
    if ex is None:
        mac = None
    else:
        mac = 0.7 * _clamp(ex / 90) + 0.3 * (1 - _clamp((gl or 0) / 10))
    dims.append(("MAC: execução do teto e glosa", 200, mac,
                 "70% execução (90% ou mais = máximo) + 30% glosa (10% ou mais = 0)"))

    s = k["siops"]["aplicado_pct"]
    if s is None:
        sp = None
    elif s < 15:
        sp = 0.0
    elif s < 18:
        sp = 0.5 + (s - 15) / 6
    else:
        sp = 1.0
    dims.append(("SIOPS: aplicação em saúde", 200, sp, "abaixo de 15% = 0; 15% = 50%; 18% ou mais = máximo"))

    eq = k["equipes"]
    ep = (eq["sem_pendencia"] / eq["total"]) if eq["total"] else None
    dims.append(("Equipes sem pendência", 200, ep, "equipes sem alerta de custeio, composição ou produção ÷ total"))

    detalhes, total, peso_valido = [], 0.0, 0
    for nome, peso, frac, regra in dims:
        pontos = None if frac is None else round(peso * frac)
        if pontos is not None:
            total += pontos
            peso_valido += peso
        detalhes.append({"dimensao": nome, "peso": peso, "pontos": pontos, "regra": regra})
    nota = round(total / peso_valido * 1000) if peso_valido else None
    if nota is None:
        classe = "sem dados"
    elif nota >= 800:
        classe = "Excelente"
    elif nota >= 600:
        classe = "Bom"
    elif nota >= 400:
        classe = "Atenção"
    else:
        classe = "Crítico"
    return {"nota": nota, "classe": classe, "dimensoes": detalhes,
            "observacao": "Nota normalizada sobre as dimensões com dado disponível."}


def serie_fns(conn, ibge6: str, meses: int = 12) -> list[dict]:
    return [
        {"competencia": r["competencia"], "valor": _f(r["valor"])}
        for r in conn.execute(
            """SELECT competencia, sum(valor) valor FROM fns_repasse WHERE ibge6 = %s
               GROUP BY competencia ORDER BY competencia DESC LIMIT %s""", (ibge6, meses)).fetchall()
    ][::-1]
