"""Testes da API contra PostgreSQL com os dados fictícios (TEST_DATABASE_URL)."""
import os
import sys
from datetime import date
from pathlib import Path

import pytest

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="defina TEST_DATABASE_URL")
RAIZ = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def client():
    os.environ["DATABASE_URL"] = URL
    sys.path.insert(0, str(RAIZ / "etl"))
    from saude_etl import db
    from saude_etl.demo import carregar_demo

    with db.connect(URL) as c:
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        db.apply_schema(c, str(RAIZ / "db" / "001_schema.sql"))
        c.commit()
        carregar_demo(c, date.today())
        org2 = c.execute("INSERT INTO organizacao (nome) VALUES ('Outra') RETURNING id").fetchone()["id"]
        c.execute("INSERT INTO usuario (organizacao_id, email, nome, api_token_hash) VALUES (%s,'o@x','O',%s)",
                  (org2, __import__("hashlib").sha256(b"outro").hexdigest()))
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


H = {"Authorization": "Bearer demo-token"}


def test_exige_token(client):
    assert client.get("/api/v1/municipios").status_code == 401


def test_multi_prefeitura_ordenado_por_risco(client):
    d = client.get("/api/v1/municipios", headers=H).json()["data"]
    assert len(d) == 3
    riscos = [m["valor_risco"] for m in d]
    assert riscos == sorted(riscos, reverse=True)


def test_isolamento_entre_organizacoes(client):
    r = client.get("/api/v1/municipios/990001/painel", headers={"Authorization": "Bearer outro"})
    assert r.status_code == 404
    assert client.get("/api/v1/alertas", headers={"Authorization": "Bearer outro"}).json()["data"] == []


def test_painel_tem_indice_e_competencias(client):
    d = client.get("/api/v1/municipios/990001/painel", headers=H).json()["data"]
    assert 0 <= d["kpis"]["indice"]["nota"] <= 1000
    assert {c["fonte"] for c in d["competencias"]} >= {"fns", "sia", "siops"}
    assert d["acoes_recomendadas"]


def test_resolver_alerta_e_exportar(client):
    alertas = client.get("/api/v1/alertas?ibge6=990001", headers=H).json()["data"]
    alvo = alertas[0]["id"]
    assert client.post(f"/api/v1/alertas/{alvo}/resolver", headers=H).status_code == 200
    restantes = client.get("/api/v1/alertas?ibge6=990001", headers=H).json()["data"]
    assert alvo not in {a["id"] for a in restantes}
    r = client.get("/api/v1/municipios/990001/exportar?formato=csv", headers=H)
    assert r.status_code == 200 and "regra;severidade" in r.text
    assert client.get("/api/v1/municipios/990001/exportar", headers=H).content[:2] == b"PK"


def test_link_publico_e_revogacao(client):
    r = client.post("/api/v1/tokens-publicos", json={"ibge6": "990002"}, headers=H).json()["data"]
    pub = client.get(f"/api/public/{r['token']}")
    assert pub.status_code == 200 and "equipes" not in pub.json()["data"]
    assert client.delete(f"/api/v1/tokens-publicos/{r['token']}", headers=H).status_code == 200
    assert client.get(f"/api/public/{r['token']}").status_code == 404
