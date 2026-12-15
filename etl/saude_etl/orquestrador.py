"""Orquestrador diário.

  02:00 (America/Sao_Paulo)  monitor + ingestão idempotente de todas as fontes
  05:00                      motor de verificadores (alertas)

Uso:
  python -m saude_etl agendar          # processo de longa duração com APScheduler
  python -m saude_etl coletar [fonte]  # roda a coleta agora (todas ou uma fonte)
  python -m saude_etl alertas          # roda os verificadores agora
  python -m saude_etl schema           # aplica db/001_schema.sql
  python -m saude_etl demo             # carrega dados fictícios para ver os painéis
  python -m saude_etl admin --email voce@exemplo.org --organizacao "Nome"
                                       # cria/atualiza o administrador; senha inicial em ADMIN_SENHA_INICIAL
  python -m saude_etl organizacao "Nome" 316990,310620 --email voce@exemplo.org
                                       # cria organização, carteira e token de acesso
"""
from __future__ import annotations

import argparse
import json
import logging
import os
from datetime import date
from pathlib import Path

from . import db
from .collectors.aps_pagamento import ColetorAPSPagamento
from .collectors.arquivo import ColetorArquivo
from .collectors.datasus import ColetorCNES, ColetorSIA, ColetorSIH
from .collectors.emendas import ColetorEmendas
from .collectors.fns import ColetorFNS
from .collectors.ibge import ColetorIBGE
from .collectors.sigtap import ColetorSIGTAP
from .collectors.siops import ColetorSIOPS
from .collectors.sismac import ColetorSISMAC
from .rules import engine

log = logging.getLogger("saude_etl")
RAIZ = Path(__file__).resolve().parents[2]
SCHEMA = RAIZ / "db"


def carteira(conn) -> list[dict]:
    """Municípios acompanhados por pelo menos um tenant."""
    return conn.execute(
        """SELECT DISTINCT m.ibge6, m.ibge7, m.uf, m.nome
           FROM municipio m JOIN carteira c ON c.ibge6 = m.ibge6 ORDER BY m.ibge6"""
    ).fetchall()


def coletores(municipios: list[dict], so: str | None = None):
    todos = {
        "ibge": lambda: ColetorIBGE(municipios),
        "cnes": lambda: ColetorCNES(municipios),
        "sia": lambda: ColetorSIA(municipios),
        "sih": lambda: ColetorSIH(municipios),
        "sigtap": lambda: ColetorSIGTAP(municipios),
        "emendas": lambda: ColetorEmendas(municipios),
        "fns": lambda: ColetorFNS(municipios),
        "siops": lambda: ColetorSIOPS(municipios),
        "aps_pag": lambda: ColetorAPSPagamento(municipios),
        "sismac": lambda: ColetorSISMAC(municipios),
        # produção APS (SISAB) só abre em sessão de navegador: segue por arquivo exportado
        "aps_prod": lambda: ColetorArquivo(municipios, "aps_prod"),
    }
    if so:
        return [todos[so]()]
    return [fab() for fab in todos.values()]


def coletar(so: str | None = None, hoje: date | None = None) -> list[dict]:
    hoje = hoje or date.today()
    resumos = []
    with db.connect() as conn:
        municipios = carteira(conn)
        if not municipios and so not in (None, "ibge"):
            log.warning("nenhum município em carteira; cadastre uma organização e sua carteira")
        for c in coletores(municipios, so):
            if not municipios and c.fonte != "ibge":
                continue
            r = c.executar(conn, hoje)
            log.info("coleta %s: %s", c.fonte, r)
            resumos.append(r)
    return resumos


def alertas(hoje: date | None = None) -> dict:
    with db.connect() as conn:
        r = engine.executar(conn, hoje)
        log.info("alertas: %s", r)
        return r


def criar_organizacao(nome: str, codigos: list[str], email: str) -> dict:
    import hashlib
    import secrets

    ibges = [c.strip()[:6] for c in codigos if c.strip()]
    with db.connect() as conn:
        existentes = {r["ibge6"] for r in conn.execute(
            "SELECT ibge6 FROM municipio WHERE ibge6 = ANY(%s)", (ibges,)).fetchall()}
        faltando = sorted(set(ibges) - existentes)
        if faltando:
            raise SystemExit(f"municípios não cadastrados: {faltando}. Rode antes: python -m saude_etl coletar ibge")
        org = conn.execute("INSERT INTO organizacao (nome) VALUES (%s) RETURNING id", (nome,)).fetchone()["id"]
        db.upsert(conn, "carteira", [{"organizacao_id": org, "ibge6": i} for i in ibges], ["organizacao_id", "ibge6"])
        token = secrets.token_urlsafe(32)
        conn.execute(
            "INSERT INTO usuario (organizacao_id, email, nome, perfil, api_token_hash) VALUES (%s,%s,%s,'admin',%s)",
            (org, email, email.split("@")[0], hashlib.sha256(token.encode()).hexdigest()))
    return {"organizacao_id": org, "municipios": ibges, "token": token,
            "aviso": "guarde o token: ele não é exibido de novo"}


def criar_admin(email: str, organizacao: str, nome: str | None = None) -> dict:
    """Cria (ou redefine) o administrador da organização com troca de senha obrigatória.

    A senha inicial vem de ADMIN_SENHA_INICIAL e nunca é gravada em claro.
    """
    from .senhas import gerar_hash

    senha = os.environ.get("ADMIN_SENHA_INICIAL")
    if not senha:
        raise SystemExit("defina ADMIN_SENHA_INICIAL com a senha provisória do administrador")
    email = email.strip().lower()
    with db.connect() as conn:
        db.apply_schema(conn, str(SCHEMA))
        org = conn.execute("SELECT id FROM organizacao WHERE nome = %s ORDER BY id LIMIT 1", (organizacao,)).fetchone()
        org_id = org["id"] if org else conn.execute(
            "INSERT INTO organizacao (nome) VALUES (%s) RETURNING id", (organizacao,)).fetchone()["id"]
        conn.execute(
            """INSERT INTO usuario (organizacao_id, email, nome, perfil, senha_hash, troca_senha, ativo)
               VALUES (%s, %s, %s, 'admin', %s, TRUE, TRUE)
               ON CONFLICT (email) DO UPDATE SET organizacao_id = EXCLUDED.organizacao_id, perfil = 'admin',
                 senha_hash = EXCLUDED.senha_hash, troca_senha = TRUE, ativo = TRUE,
                 tentativas_falhas = 0, bloqueado_ate = NULL""",
            (org_id, email, nome or email.split("@")[0], gerar_hash(senha)))
    return {"organizacao_id": org_id, "email": email, "perfil": "admin",
            "aviso": "no primeiro acesso o sistema exige uma senha nova"}


def agendar() -> None:
    from apscheduler.schedulers.blocking import BlockingScheduler

    tz = os.environ.get("TZ_AGENDA", "America/Sao_Paulo")
    s = BlockingScheduler(timezone=tz)
    s.add_job(coletar, "cron", hour=2, minute=0, id="coleta", max_instances=1, coalesce=True)
    s.add_job(alertas, "cron", hour=5, minute=0, id="alertas", max_instances=1, coalesce=True)
    log.info("agendado: coleta 02:00 e alertas 05:00 (%s)", tz)
    s.start()


def main(argv=None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    p = argparse.ArgumentParser(prog="saude_etl")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("agendar")
    c = sub.add_parser("coletar")
    c.add_argument("fonte", nargs="?")
    sub.add_parser("alertas")
    sub.add_parser("schema")
    sub.add_parser("demo")
    o = sub.add_parser("organizacao")
    o.add_argument("nome")
    o.add_argument("municipios", help="códigos IBGE de 6 ou 7 dígitos separados por vírgula")
    o.add_argument("--email", required=True)
    ad = sub.add_parser("admin")
    ad.add_argument("--email", required=True)
    ad.add_argument("--organizacao", required=True)
    ad.add_argument("--nome", default=None)
    a = p.parse_args(argv)

    if a.cmd == "agendar":
        agendar()
    elif a.cmd == "coletar":
        print(json.dumps(coletar(a.fonte), default=str, ensure_ascii=False, indent=2))
    elif a.cmd == "alertas":
        print(json.dumps(alertas(), default=str, ensure_ascii=False, indent=2))
    elif a.cmd == "schema":
        with db.connect() as conn:
            db.apply_schema(conn, str(SCHEMA))
        print("schema aplicado")
    elif a.cmd == "organizacao":
        print(json.dumps(criar_organizacao(a.nome, a.municipios.split(","), a.email), ensure_ascii=False, indent=2))
    elif a.cmd == "admin":
        print(json.dumps(criar_admin(a.email, a.organizacao, a.nome), ensure_ascii=False, indent=2))
    elif a.cmd == "demo":
        from .demo import carregar_demo
        with db.connect() as conn:
            db.apply_schema(conn, str(SCHEMA))
            info = carregar_demo(conn)
        print(json.dumps(info, ensure_ascii=False, indent=2))
