"""Contrato comum dos coletores.

Cada coletor implementa duas perguntas:
  1. ``disponiveis``: quais (escopo, competência) a fonte publicou e que valem checar hoje?
  2. ``baixar``: dado um (escopo, competência), quais linhas vão para quais tabelas?

O ``executar`` cuida do resto: compara o hash com a última carga, faz upsert
idempotente só quando mudou, marca a competência e grava o log em ``etl_run``.
Assim, rodar o job duas vezes no mesmo dia não duplica nada.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date

from .. import db

log = logging.getLogger(__name__)


@dataclass
class Lote:
    """Resultado de uma coleta: linhas por tabela, com a chave natural de cada uma."""

    tabelas: dict[str, tuple[list[str], list[dict]]] = field(default_factory=dict)
    status: str = "completa"  # completa | consolidando | parcial | preliminar | vazio (nada publicado ainda)
    ignorar_no_hash: set = field(default_factory=set)  # ex.: data da foto, que muda todo dia

    def add(self, tabela: str, chave: list[str], linhas: list[dict]) -> None:
        if tabela in self.tabelas:
            self.tabelas[tabela][1].extend(linhas)
        else:
            self.tabelas[tabela] = (chave, list(linhas))

    @property
    def total(self) -> int:
        return sum(len(r) for _, r in self.tabelas.values())

    def hash(self) -> str:
        allrows = []
        for nome in sorted(self.tabelas):
            allrows.append({"_t": nome})
            allrows.extend({k: v for k, v in r.items() if k not in self.ignorar_no_hash}
                           for r in self.tabelas[nome][1])
        return db.rows_hash(allrows)


class Coletor:
    fonte: str = ""

    def __init__(self, municipios: list[dict]):
        # municipios: [{'ibge6','ibge7','uf','nome'}] — carteira somada de todos os tenants
        self.municipios = municipios
        self.ibge6 = {m["ibge6"] for m in municipios}
        self.ufs = sorted({m["uf"] for m in municipios})

    def disponiveis(self, hoje: date) -> list[tuple[str, str]]:
        raise NotImplementedError

    def baixar(self, escopo: str, competencia: str) -> Lote:
        raise NotImplementedError

    def pos_carga(self, conn, escopo: str, competencia: str) -> None:
        """Gancho opcional executado na mesma transação, depois de gravar um lote novo."""

    def executar(self, conn, hoje: date) -> dict:
        resumo = {"fonte": self.fonte, "carregadas": [], "sem_novidade": 0, "erros": []}
        try:
            alvos = self.disponiveis(hoje)
        except Exception as exc:  # fonte fora do ar não derruba as outras
            log.exception("monitor %s falhou", self.fonte)
            db.log_run(conn, self.fonte, "BR", None, "monitor", "erro", mensagem=str(exc)[:500])
            resumo["erros"].append(str(exc))
            return resumo
        db.log_run(conn, self.fonte, "BR", None, "monitor", "ok", len(alvos))

        for escopo, comp in alvos:
            try:
                lote = self.baixar(escopo, comp)
                if lote.status == "vazio" and not lote.total:
                    # a fonte ainda não publicou este recorte: não marca a competência como carregada
                    db.log_run(conn, self.fonte, escopo, comp, "ingestao", "sem_novidade", mensagem="ainda não publicado")
                    resumo["sem_novidade"] += 1
                    continue
                h = lote.hash()
                anterior = db.loaded_competencia(conn, self.fonte, escopo, comp)
                if anterior and anterior["hash_arquivo"] == h and anterior["status"] == lote.status:
                    db.log_run(conn, self.fonte, escopo, comp, "ingestao", "sem_novidade")
                    resumo["sem_novidade"] += 1
                    continue
                for tabela, (chave, linhas) in lote.tabelas.items():
                    db.upsert(conn, tabela, linhas, chave)
                self.pos_carga(conn, escopo, comp)
                db.mark_competencia(conn, self.fonte, escopo, comp, lote.status, h, lote.total)
                db.log_run(conn, self.fonte, escopo, comp, "ingestao", "ok", lote.total)
                conn.commit()
                resumo["carregadas"].append((escopo, comp, lote.total))
            except Exception as exc:
                conn.rollback()
                log.exception("ingestao %s %s %s falhou", self.fonte, escopo, comp)
                db.log_run(conn, self.fonte, escopo, comp, "ingestao", "erro", mensagem=str(exc)[:500])
                conn.commit()
                resumo["erros"].append(f"{escopo}/{comp}: {exc}")
        return resumo
