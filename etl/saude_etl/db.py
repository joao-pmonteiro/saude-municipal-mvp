"""Acesso ao PostgreSQL usado pelos coletores e pelo motor de alertas."""
from __future__ import annotations

import hashlib
import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Iterator, Sequence

import psycopg
from psycopg.rows import dict_row

DEFAULT_URL = "postgresql://postgres@localhost:5432/saude"


def database_url() -> str:
    return os.environ.get("DATABASE_URL", DEFAULT_URL)


@contextmanager
def connect(url: str | None = None) -> Iterator[psycopg.Connection]:
    conn = psycopg.connect(url or database_url(), row_factory=dict_row)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def apply_schema(conn: psycopg.Connection, path: str) -> None:
    """Aplica um arquivo .sql ou, se for pasta, todos os .sql dela em ordem."""
    p = Path(path)
    arquivos = sorted(p.glob("*.sql")) if p.is_dir() else [p]
    for arq in arquivos:
        conn.execute(arq.read_text(encoding="utf-8"))


def upsert(
    conn: psycopg.Connection,
    table: str,
    rows: Sequence[dict],
    key: Sequence[str],
) -> int:
    """Insere ou atualiza linhas pela chave natural. Idempotente."""
    if not rows:
        return 0
    cols = list(rows[0].keys())
    updates = [c for c in cols if c not in key]
    placeholders = ", ".join(f"%({c})s" for c in cols)
    conflict = ", ".join(key)
    if updates:
        set_clause = ", ".join(f"{c} = EXCLUDED.{c}" for c in updates)
        action = f"DO UPDATE SET {set_clause}"
    else:
        action = "DO NOTHING"
    sql = (
        f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({placeholders}) "
        f"ON CONFLICT ({conflict}) {action}"
    )
    with conn.cursor() as cur:
        cur.executemany(sql, rows)
    return len(rows)


def rows_hash(rows: Iterable[dict]) -> str:
    h = hashlib.sha256()
    for r in rows:
        h.update(json.dumps(r, sort_keys=True, default=str).encode())
    return h.hexdigest()


def loaded_competencia(conn, fonte: str, escopo: str, competencia: str) -> dict | None:
    return conn.execute(
        "SELECT * FROM competencia_fonte WHERE fonte=%s AND escopo=%s AND competencia=%s",
        (fonte, escopo, competencia),
    ).fetchone()


def mark_competencia(conn, fonte, escopo, competencia, status, hash_arquivo, linhas) -> None:
    conn.execute(
        """
        INSERT INTO competencia_fonte (fonte, escopo, competencia, status, hash_arquivo, linhas, extraido_em)
        VALUES (%s, %s, %s, %s, %s, %s, now())
        ON CONFLICT (fonte, escopo, competencia) DO UPDATE
          SET status = EXCLUDED.status, hash_arquivo = EXCLUDED.hash_arquivo,
              linhas = EXCLUDED.linhas, extraido_em = now()
        """,
        (fonte, escopo, competencia, status, hash_arquivo, linhas),
    )


def log_run(conn, fonte, escopo, competencia, etapa, status, linhas=0, mensagem=None) -> None:
    conn.execute(
        """
        INSERT INTO etl_run (fonte, escopo, competencia, etapa, status, linhas, mensagem, finalizado_em)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (fonte, escopo, competencia, etapa, status, linhas, mensagem, datetime.now(timezone.utc)),
    )


def sha_cns(cns: str) -> str:
    """CNS de profissional nunca é armazenado em claro."""
    salt = os.environ.get("CNS_SALT", "trocar-em-producao")
    return hashlib.sha256((salt + cns.strip()).encode()).hexdigest()[:32]
