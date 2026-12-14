"""Testes contra um PostgreSQL real (TEST_DATABASE_URL). Pulados se não houver banco."""
import os
from datetime import date
from pathlib import Path

import psycopg
import pytest

from saude_etl import db
from saude_etl.collectors.base import Coletor, Lote
from saude_etl.demo import carregar_demo
from saude_etl.rules import engine

URL = os.environ.get("TEST_DATABASE_URL")
SCHEMA = Path(__file__).resolve().parents[2] / "db" / "001_schema.sql"
pytestmark = pytest.mark.skipif(not URL, reason="defina TEST_DATABASE_URL")


@pytest.fixture()
def conn():
    with db.connect(URL) as c:
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        db.apply_schema(c, str(SCHEMA))
        c.commit()
        yield c


def test_demo_dispara_todas_as_regras(conn):
    info = carregar_demo(conn, date(2026, 12, 14))
    assert info["alertas"]["erros"] == []
    regras = {r["regra"] for r in conn.execute("SELECT DISTINCT regra FROM alerta").fetchall()}
    assert regras == {f"ALT-{i:03d}" for i in range(1, 13)}


def test_alertas_idempotentes_e_autoresolucao(conn):
    carregar_demo(conn, date(2026, 12, 14))
    n1 = conn.execute("SELECT count(*) n FROM alerta").fetchone()["n"]
    r = engine.executar(conn, date(2026, 12, 14))
    assert r["novos"] == 0
    assert conn.execute("SELECT count(*) n FROM alerta").fetchone()["n"] == n1
    # corrige a emenda parada: o alerta some na próxima execução
    conn.execute("UPDATE emenda SET pago = empenhado WHERE codigo = 'DEMO99000101'")
    conn.commit()
    engine.executar(conn, date(2026, 12, 14))
    st = conn.execute("SELECT status, resolucao FROM alerta WHERE entidade = 'DEMO99000101'").fetchone()
    assert st == {"status": "resolvido", "resolucao": "auto"}


class _Fake(Coletor):
    fonte = "fns"

    def __init__(self, municipios, valor):
        super().__init__(municipios)
        self.valor = valor

    def disponiveis(self, hoje):
        return [("MG", "202612")]

    def baixar(self, escopo, comp):
        lote = Lote()
        lote.add("fns_repasse", ["ibge6", "competencia", "bloco", "acao", "componente"],
                 [{"ibge6": "316990", "competencia": comp, "bloco": "custeio", "acao": "APS",
                   "componente": "", "valor": self.valor}])
        return lote


def test_coletor_idempotente(conn):
    conn.execute("INSERT INTO municipio (ibge6, ibge7, nome, uf) VALUES ('316990','3169901','Ubá','MG')")
    m = [{"ibge6": "316990", "ibge7": "3169901", "uf": "MG", "nome": "Ubá"}]
    r1 = _Fake(m, 100).executar(conn, date(2026, 12, 14))
    r2 = _Fake(m, 100).executar(conn, date(2026, 12, 14))
    r3 = _Fake(m, 150).executar(conn, date(2026, 12, 14))
    assert len(r1["carregadas"]) == 1 and r2["sem_novidade"] == 1 and len(r3["carregadas"]) == 1
    assert conn.execute("SELECT valor FROM fns_repasse").fetchone()["valor"] == 150
    assert conn.execute("SELECT count(*) n FROM fns_repasse").fetchone()["n"] == 1
