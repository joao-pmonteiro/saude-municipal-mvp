"""Administração: usuários e perfis, carteira de municípios e painel de cargas."""
from __future__ import annotations

import os
import threading
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .auth import auditar, exige, usuario_atual
from .db import get_conn
from .etl_path import senhas

router = APIRouter(prefix="/api/v1", tags=["administração"])
PERFIS = {"admin", "gestor", "leitor"}
TZ = ZoneInfo("America/Sao_Paulo")


def ok(data, message="ok"):
    from .main import _json
    return {"success": True, "message": message, "data": _json(data)}


# ------------------------------------------------------------ usuários

class NovoUsuario(BaseModel):
    email: str
    nome: str
    perfil: str = "leitor"


class AlteraUsuario(BaseModel):
    nome: str | None = None
    perfil: str | None = None
    ativo: bool | None = None


@router.get("/usuarios")
def listar_usuarios(u=Depends(exige("admin")), conn=Depends(get_conn)):
    return ok(conn.execute(
        """SELECT id, email, nome, perfil, ativo, troca_senha, ultimo_acesso, criado_em
           FROM usuario WHERE organizacao_id = %s ORDER BY nome""", (u["organizacao_id"],)).fetchall())


@router.post("/usuarios")
def criar_usuario(body: NovoUsuario, u=Depends(exige("admin")), conn=Depends(get_conn)):
    if body.perfil not in PERFIS:
        raise HTTPException(400, "perfil inválido")
    email = body.email.strip().lower()
    if "@" not in email:
        raise HTTPException(400, "e-mail inválido")
    if conn.execute("SELECT 1 FROM usuario WHERE email = %s", (email,)).fetchone():
        raise HTTPException(409, "já existe um usuário com este e-mail")
    temp = senhas.senha_temporaria()
    novo = conn.execute(
        """INSERT INTO usuario (organizacao_id, email, nome, perfil, senha_hash, troca_senha)
           VALUES (%s, %s, %s, %s, %s, TRUE) RETURNING id, email, nome, perfil""",
        (u["organizacao_id"], email, body.nome.strip(), body.perfil, senhas.gerar_hash(temp))).fetchone()
    auditar(conn, u, "usuario_criado", {"email": email, "perfil": body.perfil})
    conn.commit()
    return ok({**novo, "senha_provisoria": temp},
              "repasse a senha provisória ao usuário; ela é exibida só agora e deve ser trocada no primeiro acesso")


def _usuario_da_org(conn, org: int, uid: int) -> dict:
    alvo = conn.execute("SELECT * FROM usuario WHERE id = %s AND organizacao_id = %s", (uid, org)).fetchone()
    if not alvo:
        raise HTTPException(404, "usuário não encontrado")
    return alvo


def _restaria_admin(conn, org: int, exceto: int) -> bool:
    return bool(conn.execute(
        "SELECT 1 FROM usuario WHERE organizacao_id = %s AND perfil = 'admin' AND ativo AND id <> %s",
        (org, exceto)).fetchone())


@router.patch("/usuarios/{uid}")
def alterar_usuario(uid: int, body: AlteraUsuario, u=Depends(exige("admin")), conn=Depends(get_conn)):
    alvo = _usuario_da_org(conn, u["organizacao_id"], uid)
    if body.perfil is not None and body.perfil not in PERFIS:
        raise HTTPException(400, "perfil inválido")
    perde_admin = alvo["perfil"] == "admin" and (
        (body.perfil and body.perfil != "admin") or body.ativo is False)
    if perde_admin and not _restaria_admin(conn, u["organizacao_id"], uid):
        raise HTTPException(400, "a organização precisa de pelo menos um administrador ativo")
    conn.execute(
        """UPDATE usuario SET nome = COALESCE(%s, nome), perfil = COALESCE(%s, perfil), ativo = COALESCE(%s, ativo)
           WHERE id = %s""", (body.nome, body.perfil, body.ativo, uid))
    if body.ativo is False:
        conn.execute("DELETE FROM sessao WHERE usuario_id = %s", (uid,))
    auditar(conn, u, "usuario_alterado", {"id": uid, **body.model_dump(exclude_none=True)})
    conn.commit()
    return ok({"id": uid}, "usuário atualizado")


@router.post("/usuarios/{uid}/redefinir-senha")
def redefinir_senha(uid: int, u=Depends(exige("admin")), conn=Depends(get_conn)):
    _usuario_da_org(conn, u["organizacao_id"], uid)
    temp = senhas.senha_temporaria()
    conn.execute("""UPDATE usuario SET senha_hash = %s, troca_senha = TRUE, tentativas_falhas = 0,
                    bloqueado_ate = NULL WHERE id = %s""", (senhas.gerar_hash(temp), uid))
    conn.execute("DELETE FROM sessao WHERE usuario_id = %s", (uid,))
    auditar(conn, u, "senha_redefinida", {"id": uid})
    conn.commit()
    return ok({"id": uid, "senha_provisoria": temp}, "senha provisória gerada; troca obrigatória no próximo acesso")


# ------------------------------------------------------------ municípios

class NovoMunicipio(BaseModel):
    ibge: str


@router.get("/ibge/municipios")
def buscar_municipios(q: str, u=Depends(usuario_atual), conn=Depends(get_conn)):
    q = q.strip()
    if len(q) < 2:
        return ok([])
    if q.isdigit():
        rows = conn.execute("SELECT ibge6, ibge7, nome, uf, populacao FROM municipio WHERE ibge7 LIKE %s OR ibge6 LIKE %s "
                            "ORDER BY nome LIMIT 20", (q + "%", q + "%")).fetchall()
    else:
        rows = conn.execute(
            """SELECT ibge6, ibge7, nome, uf, populacao FROM municipio
               WHERE unaccent_lower(nome) LIKE '%%' || unaccent_lower(%s) || '%%'
               ORDER BY nome LIMIT 20""", (q,)).fetchall()
    return ok(rows)


@router.post("/carteira")
def adicionar_municipio(body: NovoMunicipio, u=Depends(exige("admin")), conn=Depends(get_conn)):
    ibge6 = body.ibge.strip()[:6]
    m = conn.execute("SELECT ibge6, nome, uf FROM municipio WHERE ibge6 = %s", (ibge6,)).fetchone()
    if not m:
        raise HTTPException(404, "município não encontrado no cadastro do IBGE; rode a carga do IBGE no painel de cargas")
    conn.execute("INSERT INTO carteira (organizacao_id, ibge6) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                 (u["organizacao_id"], ibge6))
    auditar(conn, u, "municipio_adicionado", {"ibge6": ibge6})
    conn.commit()
    if os.environ.get("COLETA_AO_ADICIONAR", "1") == "1":
        _coletar_em_segundo_plano(None)  # traz os dados do município novo sem esperar a madrugada
    return ok(m, "município adicionado; a coleta dos dados começou")


@router.delete("/carteira/{ibge6}")
def remover_municipio(ibge6: str, u=Depends(exige("admin")), conn=Depends(get_conn)):
    r = conn.execute("DELETE FROM carteira WHERE organizacao_id = %s AND ibge6 = %s RETURNING ibge6",
                     (u["organizacao_id"], ibge6)).fetchone()
    if not r:
        raise HTTPException(404, "município não está na carteira")
    auditar(conn, u, "municipio_removido", {"ibge6": ibge6})
    conn.commit()
    return ok(r, "município removido da carteira")


# ------------------------------------------------------------ painel de cargas

def _proxima_verificacao(agora: datetime) -> datetime:
    alvo = agora.replace(hour=2, minute=0, second=0, microsecond=0)
    return alvo if alvo > agora else alvo + timedelta(days=1)


@router.get("/admin/cargas")
def painel_cargas(u=Depends(exige("admin")), conn=Depends(get_conn)):
    fontes = conn.execute(
        """
        SELECT f.codigo, f.nome, f.periodicidade, f.defasagem_esperada, f.url_referencia, f.modo,
               cf.competencia, cf.status AS status_competencia, cf.extraido_em AS ultima_carga, cf.linhas,
               ok.finalizado_em AS ultima_verificacao_ok,
               er.finalizado_em AS ultimo_erro_em, er.mensagem AS ultimo_erro
        FROM fonte f
        LEFT JOIN LATERAL (SELECT * FROM competencia_fonte c WHERE c.fonte = f.codigo
                           ORDER BY c.competencia DESC, c.extraido_em DESC LIMIT 1) cf ON TRUE
        LEFT JOIN LATERAL (SELECT finalizado_em FROM etl_run r WHERE r.fonte = f.codigo AND r.status <> 'erro'
                           ORDER BY r.id DESC LIMIT 1) ok ON TRUE
        LEFT JOIN LATERAL (SELECT finalizado_em, mensagem FROM etl_run r WHERE r.fonte = f.codigo AND r.status = 'erro'
                           ORDER BY r.id DESC LIMIT 1) er ON TRUE
        ORDER BY f.codigo
        """).fetchall()
    for f in fontes:
        if f["ultimo_erro_em"] and (not f["ultima_verificacao_ok"] or f["ultimo_erro_em"] > f["ultima_verificacao_ok"]):
            f["situacao"] = "erro"
        elif f["ultima_carga"]:
            f["situacao"] = "ok"
        else:
            f["situacao"] = "sem carga"
    execucoes = conn.execute(
        """SELECT id, fonte, escopo, competencia, etapa, status, linhas, mensagem, finalizado_em
           FROM etl_run ORDER BY id DESC LIMIT 50""").fetchall()
    agora = datetime.now(TZ)
    return ok({"fontes": fontes, "execucoes": execucoes, "coleta_em_andamento": _rodando.locked(),
               "proxima_coleta": _proxima_verificacao(agora).isoformat(),
               "proximos_alertas": _proxima_verificacao(agora).replace(hour=5).isoformat()})


_rodando = threading.Lock()


def _coletar_em_segundo_plano(fonte: str | None) -> bool:
    if _rodando.locked():
        return False

    def job():
        with _rodando:
            from saude_etl import orquestrador
            orquestrador.coletar(fonte)
            orquestrador.alertas()

    threading.Thread(target=job, daemon=True).start()
    return True


class Coletar(BaseModel):
    fonte: str | None = None


@router.post("/admin/coletar")
def coletar_agora(body: Coletar, u=Depends(exige("admin")), conn=Depends(get_conn)):
    iniciou = _coletar_em_segundo_plano(body.fonte)
    if not iniciou:
        raise HTTPException(409, "já existe uma coleta em andamento")
    auditar(conn, u, "coleta_manual", {"fonte": body.fonte})
    conn.commit()
    return ok({"fonte": body.fonte or "todas"}, "coleta iniciada; acompanhe no painel de cargas")


@router.get("/admin/auditoria")
def auditoria(u=Depends(exige("admin")), conn=Depends(get_conn)):
    return ok(conn.execute(
        """SELECT a.criado_em, a.acao, a.detalhe, us.email FROM auditoria a LEFT JOIN usuario us ON us.id = a.usuario_id
           WHERE a.organizacao_id = %s ORDER BY a.id DESC LIMIT 100""", (u["organizacao_id"],)).fetchall())
