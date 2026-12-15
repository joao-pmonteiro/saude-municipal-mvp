"""Login por e-mail e senha, sessões, troca obrigatória de senha e perfis."""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel

from .db import get_conn
from .etl_path import senhas

router = APIRouter(prefix="/api/v1/auth", tags=["acesso"])

SESSAO_HORAS = 12
MAX_TENTATIVAS = 5
BLOQUEIO_MIN = 15
ORDEM_PERFIL = {"leitor": 0, "gestor": 1, "admin": 2}


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def auditar(conn, usuario: dict | None, acao: str, detalhe: dict | None = None) -> None:
    from psycopg.types.json import Jsonb

    conn.execute(
        "INSERT INTO auditoria (organizacao_id, usuario_id, acao, detalhe) VALUES (%s, %s, %s, %s)",
        (usuario and usuario["organizacao_id"], usuario and usuario["id"], acao, Jsonb(detalhe or {})))


def _carregar_usuario(conn, authorization: str | None) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "faça login")
    h = token_hash(authorization.split(" ", 1)[1].strip())
    u = conn.execute(
        """SELECT u.id, u.organizacao_id, u.email, u.nome, u.perfil, u.troca_senha, o.nome AS organizacao
           FROM sessao s JOIN usuario u ON u.id = s.usuario_id JOIN organizacao o ON o.id = u.organizacao_id
           WHERE s.token_hash = %s AND s.expira_em > now() AND u.ativo""", (h,)).fetchone()
    if not u:
        # token de integração (API), sem expiração, nunca exige troca de senha
        u = conn.execute(
            """SELECT u.id, u.organizacao_id, u.email, u.nome, u.perfil, FALSE AS troca_senha, o.nome AS organizacao
               FROM usuario u JOIN organizacao o ON o.id = u.organizacao_id
               WHERE u.api_token_hash = %s AND u.ativo""", (h,)).fetchone()
    if not u:
        raise HTTPException(401, "sessão expirada ou inválida")
    return u


def usuario_sessao(authorization: str | None = Header(default=None), conn=Depends(get_conn)) -> dict:
    """Usuário autenticado, mesmo que ainda precise trocar a senha."""
    return _carregar_usuario(conn, authorization)


def usuario_atual(u=Depends(usuario_sessao)) -> dict:
    """Usuário autenticado e liberado: bloqueia tudo enquanto a troca de senha estiver pendente."""
    if u["troca_senha"]:
        raise HTTPException(403, "troca de senha obrigatória")
    return u


def exige(perfil_minimo: str):
    def dep(u=Depends(usuario_atual)) -> dict:
        if ORDEM_PERFIL.get(u["perfil"], -1) < ORDEM_PERFIL[perfil_minimo]:
            raise HTTPException(403, "seu perfil não permite esta ação")
        return u
    return dep


class Login(BaseModel):
    email: str
    senha: str


class TrocaSenha(BaseModel):
    senha_atual: str
    nova_senha: str


@router.post("/login")
def login(body: Login, request: Request, conn=Depends(get_conn)):
    email = body.email.strip().lower()
    u = conn.execute(
        "SELECT id, organizacao_id, senha_hash, troca_senha, ativo, tentativas_falhas, bloqueado_ate, perfil, nome "
        "FROM usuario WHERE email = %s", (email,)).fetchone()
    agora = datetime.now(timezone.utc)
    if u and u["bloqueado_ate"] and u["bloqueado_ate"] > agora:
        raise HTTPException(429, "muitas tentativas; tente de novo em alguns minutos")
    if not u or not u["ativo"] or not senhas.conferir(body.senha, u["senha_hash"]):
        if u:
            falhas = u["tentativas_falhas"] + 1
            bloqueio = agora + timedelta(minutes=BLOQUEIO_MIN) if falhas >= MAX_TENTATIVAS else None
            conn.execute("UPDATE usuario SET tentativas_falhas = %s, bloqueado_ate = %s WHERE id = %s",
                         (0 if bloqueio else falhas, bloqueio, u["id"]))
            conn.commit()
        raise HTTPException(401, "e-mail ou senha incorretos")
    token = secrets.token_urlsafe(32)
    conn.execute("INSERT INTO sessao (token_hash, usuario_id, expira_em) VALUES (%s, %s, %s)",
                 (token_hash(token), u["id"], agora + timedelta(hours=SESSAO_HORAS)))
    conn.execute("UPDATE usuario SET tentativas_falhas = 0, bloqueado_ate = NULL, ultimo_acesso = now() WHERE id = %s",
                 (u["id"],))
    conn.execute("DELETE FROM sessao WHERE expira_em < now()")
    auditar(conn, {"id": u["id"], "organizacao_id": u["organizacao_id"]}, "login")
    conn.commit()
    return {"success": True, "message": "ok",
            "data": {"token": token, "troca_senha": u["troca_senha"], "perfil": u["perfil"], "nome": u["nome"]}}


@router.post("/trocar-senha")
def trocar_senha(body: TrocaSenha, u=Depends(usuario_sessao), conn=Depends(get_conn)):
    atual = conn.execute("SELECT senha_hash FROM usuario WHERE id = %s", (u["id"],)).fetchone()
    if not senhas.conferir(body.senha_atual, atual["senha_hash"]):
        raise HTTPException(400, "a senha atual não confere")
    if body.nova_senha == body.senha_atual:
        raise HTTPException(400, "a nova senha precisa ser diferente da atual")
    motivo = senhas.validar_nova(body.nova_senha)
    if motivo:
        raise HTTPException(400, motivo)
    conn.execute("UPDATE usuario SET senha_hash = %s, troca_senha = FALSE WHERE id = %s",
                 (senhas.gerar_hash(body.nova_senha), u["id"]))
    auditar(conn, u, "troca_senha")
    conn.commit()
    return {"success": True, "message": "senha alterada", "data": None}


@router.post("/logout")
def logout(authorization: str | None = Header(default=None), conn=Depends(get_conn)):
    if authorization and authorization.lower().startswith("bearer "):
        conn.execute("DELETE FROM sessao WHERE token_hash = %s", (token_hash(authorization.split(" ", 1)[1].strip()),))
        conn.commit()
    return {"success": True, "message": "ok", "data": None}


@router.get("/me")
def me(u=Depends(usuario_sessao)):
    return {"success": True, "message": "ok", "data": u}
