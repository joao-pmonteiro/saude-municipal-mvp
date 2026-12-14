"""SIGTAP: Tabela Unificada de procedimentos, versionada por competência.

Publicada mensalmente em ftp2.datasus.gov.br/pub/sistemas/tup/downloads como
TabelaUnificada_{AAAAMM}_v{AAMMDDHHMM}.zip. Cada .txt de largura fixa vem com um
arquivo *_layout.txt (coluna, tamanho, início, fim, tipo), que usamos para ler
sem depender de posições codificadas aqui.
"""
from __future__ import annotations

import csv
import ftplib
import io
import os
import re
import zipfile
from datetime import date

from ..competencia import candidates
from .base import Coletor, Lote

FTP_HOST = os.environ.get("SIGTAP_FTP", "ftp2.datasus.gov.br")
DIR = "/pub/sistemas/tup/downloads"
PADRAO = re.compile(r"^TabelaUnificada_(\d{6})_v\d+\.zip$", re.IGNORECASE)


def listar() -> list[str]:
    with ftplib.FTP(FTP_HOST, timeout=120) as ftp:
        ftp.login()
        ftp.cwd(DIR)
        return ftp.nlst()


def baixar_zip(nome: str) -> bytes:
    buf = io.BytesIO()
    with ftplib.FTP(FTP_HOST, timeout=300) as ftp:
        ftp.login()
        ftp.cwd(DIR)
        ftp.retrbinary(f"RETR {nome}", buf.write)
    return buf.getvalue()


def ler_layout(texto: str) -> list[tuple[str, int, int]]:
    """Layout: Coluna,Tamanho,Inicio,Fim,Tipo (cabeçalho na 1ª linha)."""
    leitor = csv.reader(io.StringIO(texto))
    next(leitor, None)
    cols = []
    for linha in leitor:
        if len(linha) >= 4 and linha[0].strip():
            cols.append((linha[0].strip(), int(linha[2]), int(linha[3])))
    return cols


def ler_tabela(z: zipfile.ZipFile, base: str) -> list[dict]:
    nomes = {n.lower(): n for n in z.namelist()}
    dados = z.read(nomes[f"{base}.txt"]).decode("latin-1")
    layout = ler_layout(z.read(nomes[f"{base}_layout.txt"]).decode("latin-1"))
    out = []
    for linha in dados.splitlines():
        if not linha.strip():
            continue
        out.append({c: linha[i - 1:f].strip() for c, i, f in layout})
    return out


def parse_zip(conteudo: bytes, comp: str) -> Lote:
    lote = Lote()
    with zipfile.ZipFile(io.BytesIO(conteudo)) as z:
        procs = ler_tabela(z, "tb_procedimento")
        lote.add("sigtap_procedimento", ["competencia", "procedimento"], [
            {
                "competencia": comp,
                "procedimento": p["CO_PROCEDIMENTO"],
                "nome": p["NO_PROCEDIMENTO"],
                # VL_SA vem em centavos sem separador
                "valor_sa": int(p.get("VL_SA") or 0) / 100,
            }
            for p in procs
        ])
        lote.add("sigtap_proc_cbo", ["competencia", "procedimento", "cbo"], [
            {"competencia": comp, "procedimento": r["CO_PROCEDIMENTO"], "cbo": r["CO_OCUPACAO"]}
            for r in ler_tabela(z, "rl_procedimento_ocupacao")
        ])
        lote.add("sigtap_proc_habilitacao", ["competencia", "procedimento", "habilitacao"], [
            {"competencia": comp, "procedimento": r["CO_PROCEDIMENTO"], "habilitacao": r["CO_HABILITACAO"]}
            for r in ler_tabela(z, "rl_procedimento_habilitacao")
        ])
    return lote


class ColetorSIGTAP(Coletor):
    fonte = "sigtap"

    def __init__(self, municipios, lister=listar, downloader=baixar_zip):
        super().__init__(municipios)
        self._lister, self._down = lister, downloader
        self._arquivos: dict[str, str] = {}

    def disponiveis(self, hoje: date) -> list[tuple[str, str]]:
        por_comp: dict[str, str] = {}
        for nome in self._lister():
            m = PADRAO.match(nome)
            if m:
                comp = m.group(1)
                # se houver mais de uma versão, fica a última (nome maior = versão mais nova)
                if comp not in por_comp or nome > por_comp[comp]:
                    por_comp[comp] = nome
        self._arquivos = por_comp
        janela = set(candidates(hoje, 2))
        return [("BR", c) for c in sorted(por_comp) if c in janela]

    def baixar(self, escopo: str, competencia: str) -> Lote:
        return parse_zip(self._down(self._arquivos[competencia]), competencia)
