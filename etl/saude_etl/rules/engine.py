"""Motor de verificadores: executa o catálogo YAML e grava alertas deduplicados."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import yaml

from .. import db

log = logging.getLogger(__name__)
CATALOGO = Path(__file__).with_name("verificadores.yaml")


@dataclass
class Verificador:
    id: str
    titulo: str
    severidade: str
    sql: str
    acao: str = ""
    link: str = ""
    params: dict = field(default_factory=dict)


def carregar(caminho: Path = CATALOGO) -> list[Verificador]:
    with open(caminho, encoding="utf-8") as fh:
        itens = yaml.safe_load(fh)
    regras = [Verificador(**i) for i in itens]
    ids = [r.id for r in regras]
    if len(ids) != len(set(ids)):
        raise ValueError("IDs de verificador repetidos no catálogo")
    return regras


def siops_esperado(hoje: date) -> tuple[int, int]:
    """Último bimestre cujo prazo (30 dias após o fim do bimestre) já venceu."""
    ano, bim = hoje.year, (hoje.month - 1) // 2 + 1
    for _ in range(8):
        bim -= 1
        if bim == 0:
            ano, bim = ano - 1, 6
        mes_fim = bim * 2
        fim = date(ano + (mes_fim == 12), (mes_fim % 12) + 1, 1) - timedelta(days=1)
        if hoje > fim + timedelta(days=30):
            return ano, bim
    return ano, bim


def parametros_globais(hoje: date) -> dict:
    a, b = siops_esperado(hoje)
    return {"hoje": hoje, "siops_ano_esperado": a, "siops_bim_esperado": b}


def fingerprint(regra: str, ibge6: str, entidade: str, competencia: str) -> str:
    return f"{regra}|{ibge6}|{entidade}|{competencia}"


def executar(conn, hoje: date | None = None, regras: list[Verificador] | None = None) -> dict:
    hoje = hoje or date.today()
    regras = regras or carregar()
    globais = parametros_globais(hoje)
    inicio = datetime.now(timezone.utc)
    resumo = {"regras": 0, "ocorrencias": 0, "novos": 0, "resolvidos": 0, "erros": []}

    for r in regras:
        params = {**globais, **r.params}
        try:
            with conn.transaction():
                linhas = conn.execute(r.sql, params).fetchall()
                novos = 0
                for l in linhas:
                    fp = fingerprint(r.id, l["ibge6"], l["entidade"] or "", l["competencia"])
                    res = conn.execute(
                        """
                        INSERT INTO alerta (fingerprint, regra, ibge6, entidade, competencia, severidade,
                                            titulo, mensagem, valor_risco, acao, link)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (fingerprint) DO UPDATE SET
                          mensagem = EXCLUDED.mensagem, valor_risco = EXCLUDED.valor_risco,
                          severidade = EXCLUDED.severidade, visto_em = now(),
                          status = CASE WHEN alerta.resolucao = 'auto' THEN 'novo' ELSE alerta.status END,
                          resolucao = CASE WHEN alerta.resolucao = 'auto' THEN NULL ELSE alerta.resolucao END,
                          resolvido_em = CASE WHEN alerta.resolucao = 'auto' THEN NULL ELSE alerta.resolvido_em END
                        RETURNING (xmax = 0) AS inserido
                        """,
                        (fp, r.id, l["ibge6"], l["entidade"] or "", l["competencia"], r.severidade,
                         r.titulo, l["mensagem"], l["valor_risco"] or 0, r.acao,
                         r.link.replace("{ibge6}", l["ibge6"])),
                    ).fetchone()
                    novos += int(res["inserido"])
                # o que não reapareceu nesta execução foi resolvido na origem
                resolvidos = conn.execute(
                    """
                    UPDATE alerta SET status = 'resolvido', resolucao = 'auto', resolvido_em = now()
                    WHERE regra = %s AND status = 'novo' AND visto_em < %s
                    """,
                    (r.id, inicio),
                ).rowcount
            resumo["regras"] += 1
            resumo["ocorrencias"] += len(linhas)
            resumo["novos"] += novos
            resumo["resolvidos"] += resolvidos
            db.log_run(conn, r.id, "BR", None, "alertas", "ok", len(linhas))
        except Exception as exc:
            log.exception("verificador %s falhou", r.id)
            resumo["erros"].append(f"{r.id}: {exc}")
            db.log_run(conn, r.id, "BR", None, "alertas", "erro", mensagem=str(exc)[:500])
    conn.commit()
    return resumo
