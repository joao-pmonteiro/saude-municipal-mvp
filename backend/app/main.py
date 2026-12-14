"""API do MVP de gestão de saúde municipal.

Autenticação: cabeçalho ``Authorization: Bearer <token>`` (token do usuário, guardado como hash).
Cada usuário só enxerga os municípios da carteira da sua organização.
Rotas públicas (``/api/public/...``) usam um token revogável por município.
"""
from __future__ import annotations

import csv
import hashlib
import io
import secrets
from decimal import Decimal

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from . import kpis as K
from .db import get_conn

app = FastAPI(title="Saúde Municipal — MVP", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _json(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, dict):
        return {k: _json(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_json(x) for x in v]
    return v


def ok(data, message: str = "ok"):
    return {"success": True, "message": message, "data": _json(data)}


# ------------------------------------------------------------------ auth

def usuario_atual(authorization: str | None = Header(default=None), conn=Depends(get_conn)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "token ausente")
    u = conn.execute(
        "SELECT id, organizacao_id, nome, perfil FROM usuario WHERE api_token_hash = %s",
        (_hash(authorization.split(" ", 1)[1].strip()),)).fetchone()
    if not u:
        raise HTTPException(401, "token inválido")
    return u


def municipio_da_carteira(ibge6: str, user=Depends(usuario_atual), conn=Depends(get_conn)) -> dict:
    m = conn.execute(
        """SELECT m.* FROM municipio m JOIN carteira c ON c.ibge6 = m.ibge6
           WHERE c.organizacao_id = %s AND m.ibge6 = %s""", (user["organizacao_id"], ibge6)).fetchone()
    if not m:
        raise HTTPException(404, "município fora da carteira")
    return m


# ------------------------------------------------------------------ rotas

@app.get("/api/public/status")
def status():
    return ok({"versao": app.version})


@app.get("/api/v1/me")
def me(user=Depends(usuario_atual)):
    return ok(user)


@app.get("/api/v1/municipios")
def multi_prefeitura(user=Depends(usuario_atual), conn=Depends(get_conn)):
    """Painel Multi-Prefeitura: um resumo por município da carteira."""
    lista = conn.execute(
        """SELECT m.ibge6, m.nome, m.uf, m.populacao FROM municipio m
           JOIN carteira c ON c.ibge6 = m.ibge6 WHERE c.organizacao_id = %s ORDER BY m.nome""",
        (user["organizacao_id"],)).fetchall()
    out = []
    for m in lista:
        k = K.kpis(conn, m["ibge6"])
        out.append({**m, "indice": k["indice"]["nota"], "classe": k["indice"]["classe"],
                    "nao_recebido_aps": k["aps"]["nao_recebido"], "execucao_mac_pct": k["mac"]["execucao_pct"],
                    "siops_pct": k["siops"]["aplicado_pct"], "fns_12m": k["fns"]["ultimos_12m"],
                    "alertas_abertos": k["alertas"]["abertos"], "alertas_criticos": k["alertas"]["criticos"],
                    "valor_risco": k["alertas"]["valor_risco"]})
    out.sort(key=lambda r: -(r["valor_risco"] or 0))
    return ok(out)


@app.get("/api/v1/municipios/{ibge6}/painel")
def painel(m=Depends(municipio_da_carteira), conn=Depends(get_conn)):
    k = K.kpis(conn, m["ibge6"])
    top = conn.execute(
        """SELECT id, regra, severidade, titulo, mensagem, valor_risco, acao, link, competencia
           FROM alerta WHERE ibge6 = %s AND status = 'novo'
           ORDER BY CASE severidade WHEN 'critica' THEN 0 WHEN 'alta' THEN 1 ELSE 2 END, valor_risco DESC
           LIMIT 5""", (m["ibge6"],)).fetchall()
    return ok({"municipio": m, "kpis": k, "serie_fns": K.serie_fns(conn, m["ibge6"]),
               "acoes_recomendadas": top, "competencias": K.competencias(conn, m["ibge6"])})


@app.get("/api/v1/municipios/{ibge6}/aps")
def aps(m=Depends(municipio_da_carteira), conn=Depends(get_conn)):
    ib = m["ibge6"]
    por_equipe = conn.execute(
        """
        WITH up AS (SELECT max(competencia) c FROM aps_pagamento WHERE ibge6 = %(i)s),
             uc AS (SELECT max(competencia) c FROM cnes_equipe WHERE ibge6 = %(i)s),
             pag AS (SELECT ine, modalidade, sum(valor_pago) pago, sum(valor_potencial) potencial
                     FROM aps_pagamento, up WHERE ibge6 = %(i)s AND competencia = up.c AND ine <> ''
                     GROUP BY ine, modalidade)
        SELECT COALESCE(e.ine, p.ine) ine, COALESCE(e.tipo, p.modalidade) tipo, e.cnes,
               e.ine IS NOT NULL no_cnes, COALESCE(p.pago, 0) pago, COALESCE(p.potencial, 0) potencial,
               (SELECT string_agg(a.regra, ',') FROM alerta a
                 WHERE a.ibge6 = %(i)s AND a.entidade = COALESCE(e.ine, p.ine) AND a.status = 'novo') alertas
        FROM (SELECT ce.* FROM cnes_equipe ce, uc WHERE ce.ibge6 = %(i)s AND ce.competencia = uc.c) e
        FULL JOIN pag p ON p.ine = e.ine
        ORDER BY (COALESCE(p.potencial, 0) - COALESCE(p.pago, 0)) DESC, 1
        """, {"i": ib}).fetchall()
    componentes = conn.execute(
        """WITH up AS (SELECT max(competencia) c FROM aps_pagamento WHERE ibge6 = %(i)s)
           SELECT componente, sum(valor_pago) pago, sum(valor_potencial) potencial
           FROM aps_pagamento, up WHERE ibge6 = %(i)s AND competencia = up.c GROUP BY componente ORDER BY 1""",
        {"i": ib}).fetchall()
    return ok({"equipes": por_equipe, "componentes": componentes})


@app.get("/api/v1/municipios/{ibge6}/mac")
def mac(m=Depends(municipio_da_carteira), conn=Depends(get_conn)):
    ib = m["ibge6"]
    evolucao = conn.execute(
        """
        WITH s AS (SELECT competencia, sum(valor_apresentado) apres, sum(valor_aprovado) aprov
                   FROM sia_producao WHERE ibge6 = %(i)s AND gestao = 'M' GROUP BY competencia),
             h AS (SELECT competencia, sum(valor) FILTER (WHERE situacao = 'aprovada') aih,
                          sum(quantidade) FILTER (WHERE situacao = 'rejeitada') rejeitadas
                   FROM sih_aih WHERE ibge6 = %(i)s GROUP BY competencia)
        SELECT t.competencia, t.teto_livre, s.apres sia_apresentado, s.aprov sia_aprovado, h.aih sih_aprovado,
               h.rejeitadas aih_rejeitadas
        FROM mac_teto t LEFT JOIN s USING (competencia) LEFT JOIN h USING (competencia)
        WHERE t.ibge6 = %(i)s ORDER BY t.competencia
        """, {"i": ib}).fetchall()
    estabelecimentos = conn.execute(
        """WITH u AS (SELECT max(competencia) c FROM sia_producao WHERE ibge6 = %(i)s)
           SELECT cnes, sum(valor_apresentado) apresentado, sum(valor_aprovado) aprovado,
                  sum(valor_apresentado - valor_aprovado) glosa
           FROM sia_producao, u WHERE ibge6 = %(i)s AND competencia = u.c
           GROUP BY cnes ORDER BY glosa DESC""", {"i": ib}).fetchall()
    return ok({"evolucao": evolucao, "estabelecimentos": estabelecimentos})


@app.get("/api/v1/municipios/{ibge6}/financeiro")
def financeiro(m=Depends(municipio_da_carteira), conn=Depends(get_conn)):
    ib = m["ibge6"]
    por_acao = conn.execute(
        """SELECT competencia, acao, sum(valor) valor FROM fns_repasse WHERE ibge6 = %s
           AND competencia >= to_char(now() - interval '12 months', 'YYYYMM')
           GROUP BY competencia, acao ORDER BY competencia, acao""", (ib,)).fetchall()
    siops = conn.execute(
        """SELECT ano, bimestre, valor, receita_base, despesa_asps FROM siops_indicador
           WHERE ibge6 = %s AND indicador = '3.2' ORDER BY ano, bimestre""", (ib,)).fetchall()
    emendas = conn.execute(
        """SELECT codigo, ano, autor, tipo, empenhado, liquidado, pago, ultima_mudanca
           FROM emenda WHERE ibge6 = %s ORDER BY ano DESC, empenhado DESC""", (ib,)).fetchall()
    return ok({"fns_por_acao": por_acao, "siops": siops, "emendas": emendas,
               "projecao_siops": _projecao_siops(siops)})


def _projecao_siops(serie: list[dict]) -> dict | None:
    """Projeta receita e despesa do ano no ritmo do último bimestre (montantes, não o %)."""
    if not serie:
        return None
    ult = serie[-1]
    if not ult["receita_base"] or not ult["bimestre"]:
        return None
    fator = 6 / ult["bimestre"]
    receita, despesa = float(ult["receita_base"]) * fator, float(ult["despesa_asps"] or 0) * fator
    return {"ano": ult["ano"], "receita_projetada": receita, "despesa_projetada": despesa,
            "aplicado_projetado_pct": despesa / receita * 100 if receita else None,
            "metodo": "acumulado até o último bimestre × 6 ÷ bimestres decorridos"}


@app.get("/api/v1/alertas")
def listar_alertas(ibge6: str | None = None, status: str = "novo", severidade: str | None = None,
                   user=Depends(usuario_atual), conn=Depends(get_conn)):
    sql = """SELECT a.*, m.nome municipio FROM alerta a JOIN carteira c ON c.ibge6 = a.ibge6
             JOIN municipio m ON m.ibge6 = a.ibge6 WHERE c.organizacao_id = %(o)s AND a.status = %(s)s"""
    p = {"o": user["organizacao_id"], "s": status}
    if ibge6:
        sql += " AND a.ibge6 = %(i)s"
        p["i"] = ibge6
    if severidade:
        sql += " AND a.severidade = %(sev)s"
        p["sev"] = severidade
    sql += " ORDER BY CASE a.severidade WHEN 'critica' THEN 0 WHEN 'alta' THEN 1 ELSE 2 END, a.valor_risco DESC"
    return ok(conn.execute(sql, p).fetchall())


@app.post("/api/v1/alertas/{alerta_id}/resolver")
def resolver(alerta_id: int, user=Depends(usuario_atual), conn=Depends(get_conn)):
    r = conn.execute(
        """UPDATE alerta a SET status = 'resolvido', resolucao = 'manual', resolvido_em = now()
           FROM carteira c WHERE a.id = %s AND c.ibge6 = a.ibge6 AND c.organizacao_id = %s RETURNING a.id""",
        (alerta_id, user["organizacao_id"])).fetchone()
    conn.commit()
    if not r:
        raise HTTPException(404, "alerta não encontrado")
    return ok(r, "alerta resolvido")


@app.get("/api/v1/municipios/{ibge6}/exportar")
def exportar(formato: str = Query("xlsx", pattern="^(xlsx|csv)$"),
             m=Depends(municipio_da_carteira), conn=Depends(get_conn)):
    alertas = conn.execute(
        """SELECT regra, severidade, titulo, mensagem, valor_risco, acao, competencia, criado_em::date criado
           FROM alerta WHERE ibge6 = %s AND status = 'novo' ORDER BY valor_risco DESC""",
        (m["ibge6"],)).fetchall()
    k = K.kpis(conn, m["ibge6"])
    cols = ["regra", "severidade", "titulo", "mensagem", "valor_risco", "acao", "competencia", "criado"]
    nome = f"alertas_{m['ibge6']}"
    if formato == "csv":
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        w.writerow(cols)
        for a in alertas:
            w.writerow([a[c] for c in cols])
        return StreamingResponse(iter([buf.getvalue().encode("utf-8-sig")]), media_type="text/csv",
                                 headers={"Content-Disposition": f'attachment; filename="{nome}.csv"'})
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Resumo"
    ws.append(["Município", f"{m['nome']} - {m['uf']}"])
    ws.append(["Índice de gestão", k["indice"]["nota"], k["indice"]["classe"]])
    ws.append(["Valor em risco (alertas abertos)", k["alertas"]["valor_risco"]])
    ws.append(["Não recebido APS (última parcela)", k["aps"]["nao_recebido"]])
    ws.append(["Execução do teto MAC livre (%)", k["mac"]["execucao_pct"]])
    ws.append(["SIOPS aplicado (%)", k["siops"]["aplicado_pct"]])
    ws2 = wb.create_sheet("Alertas")
    ws2.append(cols)
    for a in alertas:
        ws2.append([_json(a[c]) if c != "criado" else str(a[c]) for c in cols])
    out = io.BytesIO()
    wb.save(out)
    return StreamingResponse(iter([out.getvalue()]),
                             media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{nome}.xlsx"'})


class NovoToken(BaseModel):
    ibge6: str
    descricao: str | None = None


@app.post("/api/v1/tokens-publicos")
def criar_token(body: NovoToken, user=Depends(usuario_atual), conn=Depends(get_conn)):
    municipio_da_carteira(body.ibge6, user, conn)
    token = secrets.token_urlsafe(24)
    conn.execute("INSERT INTO token_publico (token_hash, organizacao_id, ibge6, descricao) VALUES (%s,%s,%s,%s)",
                 (_hash(token), user["organizacao_id"], body.ibge6, body.descricao))
    conn.commit()
    return ok({"token": token, "url": f"/publico/{token}"}, "guarde o link: o token não é exibido de novo")


@app.delete("/api/v1/tokens-publicos/{token}")
def revogar_token(token: str, user=Depends(usuario_atual), conn=Depends(get_conn)):
    r = conn.execute("UPDATE token_publico SET revogado = TRUE WHERE token_hash = %s AND organizacao_id = %s RETURNING ibge6",
                     (_hash(token), user["organizacao_id"])).fetchone()
    conn.commit()
    if not r:
        raise HTTPException(404, "token não encontrado")
    return ok(r, "token revogado")


@app.get("/api/public/{token}")
def painel_publico(token: str, conn=Depends(get_conn)):
    t = conn.execute("SELECT ibge6 FROM token_publico WHERE token_hash = %s AND NOT revogado",
                     (_hash(token),)).fetchone()
    if not t:
        raise HTTPException(404, "link inválido ou revogado")
    m = conn.execute("SELECT ibge6, nome, uf, populacao FROM municipio WHERE ibge6 = %s", (t["ibge6"],)).fetchone()
    k = K.kpis(conn, t["ibge6"])
    # painel de transparência: indicadores agregados, sem detalhes operacionais por equipe
    return ok({"municipio": m, "indice": k["indice"], "fns": k["fns"], "siops": k["siops"],
               "aps": {"captacao_pct": k["aps"]["captacao_pct"], "competencia": k["aps"]["competencia"]},
               "mac": {"execucao_pct": k["mac"]["execucao_pct"], "competencia": k["mac"]["competencia"]},
               "serie_fns": K.serie_fns(conn, t["ibge6"]), "competencias": K.competencias(conn, t["ibge6"])})


@app.get("/api/v1/etl/status")
def etl_status(user=Depends(usuario_atual), conn=Depends(get_conn)):
    runs = conn.execute(
        """SELECT fonte, escopo, competencia, etapa, status, linhas, mensagem, finalizado_em
           FROM etl_run ORDER BY id DESC LIMIT 100""").fetchall()
    return ok({"competencias": K.competencias(conn, ""), "execucoes": runs})
