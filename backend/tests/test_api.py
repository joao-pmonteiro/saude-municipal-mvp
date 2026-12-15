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
    os.environ["COLETA_AO_ADICIONAR"] = "0"
    sys.path.insert(0, str(RAIZ / "etl"))
    from saude_etl import db
    from saude_etl.demo import carregar_demo

    with db.connect(URL) as c:
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        db.apply_schema(c, str(RAIZ / "db"))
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


# ------------------------------------------------------------ acesso, usuários, municípios, cargas

def _login(client, email, senha):
    return client.post("/api/v1/auth/login", json={"email": email, "senha": senha})


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def test_login_demo(client):
    r = _login(client, "demo@exemplo.org", "demo1234")
    assert r.status_code == 200 and r.json()["data"]["troca_senha"] is False
    assert client.get("/api/v1/municipios", headers=_h(r.json()["data"]["token"])).status_code == 200
    assert _login(client, "demo@exemplo.org", "errada").status_code == 401


def test_novo_usuario_troca_senha_obrigatoria_e_perfil(client):
    r = client.post("/api/v1/usuarios", headers=H,
                    json={"email": "Leitor@Exemplo.org", "nome": "Leitor", "perfil": "leitor"}).json()["data"]
    temp = r["senha_provisoria"]
    tok = _login(client, "leitor@exemplo.org", temp).json()["data"]
    assert tok["troca_senha"] is True
    assert client.get("/api/v1/municipios", headers=_h(tok["token"])).status_code == 403
    fraca = client.post("/api/v1/auth/trocar-senha", headers=_h(tok["token"]),
                        json={"senha_atual": temp, "nova_senha": "123"})
    assert fraca.status_code == 400
    assert client.post("/api/v1/auth/trocar-senha", headers=_h(tok["token"]),
                       json={"senha_atual": temp, "nova_senha": "novaSenha2026"}).status_code == 200
    assert client.get("/api/v1/municipios", headers=_h(tok["token"])).status_code == 200
    # leitor não resolve alerta nem administra usuários
    alerta = client.get("/api/v1/alertas", headers=H).json()["data"][0]["id"]
    assert client.post(f"/api/v1/alertas/{alerta}/resolver", headers=_h(tok["token"])).status_code == 403
    assert client.get("/api/v1/usuarios", headers=_h(tok["token"])).status_code == 403
    # redefinir senha derruba a sessão e exige troca de novo
    client.post(f"/api/v1/usuarios/{r['id']}/redefinir-senha", headers=H)
    assert client.get("/api/v1/municipios", headers=_h(tok["token"])).status_code == 401


def test_ultimo_admin_nao_pode_ser_rebaixado(client):
    me = client.get("/api/v1/auth/me", headers=H).json()["data"]
    r = client.patch(f"/api/v1/usuarios/{me['id']}", headers=H, json={"perfil": "leitor"})
    assert r.status_code == 400


def test_bloqueio_apos_tentativas(client):
    client.post("/api/v1/usuarios", headers=H, json={"email": "b@exemplo.org", "nome": "B", "perfil": "leitor"})
    for _ in range(5):
        _login(client, "b@exemplo.org", "errada")
    assert _login(client, "b@exemplo.org", "errada").status_code == 429


def test_carteira_busca_adicionar_remover(client):
    achados = client.get("/api/v1/ibge/municipios?q=serra", headers=H).json()["data"]
    assert any(m["ibge6"] == "990002" for m in achados)
    assert client.delete("/api/v1/carteira/990002", headers=H).status_code == 200
    assert len(client.get("/api/v1/municipios", headers=H).json()["data"]) == 2
    assert client.post("/api/v1/carteira", headers=H, json={"ibge": "9900020"}).status_code == 200
    assert client.post("/api/v1/carteira", headers=H, json={"ibge": "000000"}).status_code == 404


def test_painel_de_cargas(client):
    d = client.get("/api/v1/admin/cargas", headers=H).json()["data"]
    por_fonte = {f["codigo"]: f for f in d["fontes"]}
    assert por_fonte["sia"]["competencia"] and por_fonte["sia"]["situacao"] == "ok"
    assert por_fonte["sia"]["periodicidade"] == "mensal" and por_fonte["sia"]["url_referencia"]
    assert d["proxima_coleta"]
