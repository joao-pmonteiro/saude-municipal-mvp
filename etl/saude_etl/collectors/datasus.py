"""DATASUS (FTP público): CNES, SIA e SIH em arquivos .dbc por UF e competência.

Caminhos oficiais em ftp.datasus.gov.br/dissemin/publicos:
  SIA  produção ambulatorial  SIASUS/200801_/Dados/PA{UF}{AAMM}.dbc  (UFs grandes: PA{UF}{AAMM}a.dbc, b, c…)
  SIH  AIH reduzida           SIHSUS/200801_/Dados/RD{UF}{AAMM}.dbc
  SIH  AIH rejeitadas         SIHSUS/200801_/Dados/ER{UF}{AAMM}.dbc
  CNES equipes                CNES/200508_/Dados/EP/EP{UF}{AAMM}.dbc
  CNES profissionais          CNES/200508_/Dados/PF/PF{UF}{AAMM}.dbc
  CNES habilitações           CNES/200508_/Dados/HB/HB{UF}{AAMM}.dbc

O monitor lista o diretório (barato) e só baixa quando aparece arquivo novo
ou quando o tamanho/data mudou (o DATASUS republica competências recentes).

Os nomes de coluna seguem os layouts publicados pelo DATASUS. Onde há variação
entre versões, os parsers aceitam uma lista de nomes candidatos (ver ``_col``).
VALIDAR os mapeamentos marcados com "VALIDAR" contra o layout da competência.
"""
from __future__ import annotations

import ftplib
import os
import re
import tempfile
from datetime import date
from typing import Callable, Iterable

from .. import db
from ..competencia import candidates, yymm
from .base import Coletor, Lote

FTP_HOST = os.environ.get("DATASUS_FTP", "ftp.datasus.gov.br")
BASE = "/dissemin/publicos"
DIRS = {
    "PA": f"{BASE}/SIASUS/200801_/Dados",
    "RD": f"{BASE}/SIHSUS/200801_/Dados",
    "ER": f"{BASE}/SIHSUS/200801_/Dados",
    "EP": f"{BASE}/CNES/200508_/Dados/EP",
    "PF": f"{BASE}/CNES/200508_/Dados/PF",
    "HB": f"{BASE}/CNES/200508_/Dados/HB",
}


# ---------------------------------------------------------------- FTP / leitura

def listar(prefixo: str) -> dict[str, int]:
    """Lista arquivos do diretório do prefixo: {nome: tamanho}."""
    with ftplib.FTP(FTP_HOST, timeout=120) as ftp:
        ftp.login()
        ftp.cwd(DIRS[prefixo])
        out = {}
        for nome, fatos in ftp.mlsd(facts=["size"]) if _suporta_mlsd(ftp) else _nlst(ftp):
            if nome.upper().startswith(prefixo):
                out[nome] = int(fatos.get("size", 0))
        return out


def _suporta_mlsd(ftp: ftplib.FTP) -> bool:
    try:
        return "MLSD" in ftp.sendcmd("FEAT").upper()
    except ftplib.all_errors:
        return False


def _nlst(ftp: ftplib.FTP):
    for nome in ftp.nlst():
        try:
            tamanho = ftp.size(nome) or 0
        except ftplib.all_errors:
            tamanho = 0
        yield nome, {"size": tamanho}


def arquivos_da_competencia(lista: dict[str, int], prefixo: str, uf: str, comp: str) -> list[str]:
    padrao = re.compile(rf"^{prefixo}{uf}{yymm(comp)}[a-z]?\.dbc$", re.IGNORECASE)
    return sorted(n for n in lista if padrao.match(n))


CAMPOS_MUNICIPIO = ("CODUFMUN", "PA_UFMUN", "MUNIC_MOV", "MUN_MOV")


def ler_dbc(caminho: str, municipios: set[str] | None = None) -> list[dict]:
    """Lê um .dbc do DATASUS e devolve os registros como dicionários.

    pyreaddbc 2.x só traz ``dbc2dbf``; a leitura do .dbf é feita com dbfread (dependência dela),
    registro a registro. Com ``municipios``, guarda só as linhas desses códigos IBGE de 6 dígitos,
    para não carregar a UF inteira na memória (os arquivos de SIA/PF de MG têm milhões de linhas).
    """
    import pyreaddbc

    if hasattr(pyreaddbc, "read_dbc"):  # pyreaddbc 1.x
        regs = pyreaddbc.read_dbc(caminho, encoding="iso-8859-1").to_dict(orient="records")
    else:
        from dbfread import DBF

        dbf = caminho + ".dbf"
        pyreaddbc.dbc2dbf(caminho, dbf)
        regs = DBF(dbf, encoding="iso-8859-1", char_decode_errors="replace", load=False)
    out = []
    for r in regs:
        r = dict(r)
        if municipios is not None:
            cod = next((str(r[c]).strip()[:6] for c in CAMPOS_MUNICIPIO if r.get(c) not in (None, "")), "")
            if cod not in municipios:
                continue
        out.append(r)
    return out


def baixar_e_ler(prefixo: str, nome: str, municipios: set[str] | None = None) -> list[dict]:
    """Baixa o .dbc do FTP e devolve os registros (filtrados pelos municípios, se informados)."""
    with tempfile.TemporaryDirectory() as tmp:
        caminho = os.path.join(tmp, nome)
        with ftplib.FTP(FTP_HOST, timeout=300) as ftp, open(caminho, "wb") as fh:
            ftp.login()
            ftp.cwd(DIRS[prefixo])
            ftp.retrbinary(f"RETR {nome}", fh.write)
        return ler_dbc(caminho, municipios)


def _col(reg: dict, *nomes: str, default=""):
    for n in nomes:
        if n in reg and reg[n] not in (None, ""):
            return reg[n]
    return default


def _num(v) -> float:
    if v in (None, ""):
        return 0.0
    return float(str(v).replace(",", "."))


def _gestao(codigo_gestor: str) -> str:
    """Gestor com sufixo 0000 é a SES (gestão estadual); senão, municipal. VALIDAR."""
    s = str(codigo_gestor or "").strip()
    return "E" if s.endswith("0000") else "M"


# ---------------------------------------------------------------- parsers (puros)

def parse_sia(regs: Iterable[dict], municipios: set[str], comp: str) -> list[dict]:
    agg: dict[tuple, dict] = {}
    for r in regs:
        ibge6 = str(_col(r, "PA_UFMUN"))[:6]
        if ibge6 not in municipios:
            continue
        chave = (
            ibge6, comp, str(_col(r, "PA_CODUNI")).zfill(7), str(_col(r, "PA_PROC_ID")).zfill(10),
            str(_col(r, "PA_CBOCOD")), _gestao(_col(r, "PA_GESTAO")), str(_col(r, "PA_TPFIN")),
        )
        a = agg.setdefault(chave, {
            "ibge6": chave[0], "competencia": comp, "cnes": chave[2], "procedimento": chave[3],
            "cbo": chave[4], "gestao": chave[5], "financiamento": chave[6],
            "qtd_apresentada": 0, "qtd_aprovada": 0, "valor_apresentado": 0.0, "valor_aprovado": 0.0,
        })
        a["qtd_apresentada"] += int(_num(_col(r, "PA_QTDPRO", default=0)))
        a["qtd_aprovada"] += int(_num(_col(r, "PA_QTDAPR", default=0)))
        a["valor_apresentado"] += _num(_col(r, "PA_VALPRO", default=0))
        a["valor_aprovado"] += _num(_col(r, "PA_VALAPR", default=0))
    for a in agg.values():
        a["valor_apresentado"] = round(a["valor_apresentado"], 2)
        a["valor_aprovado"] = round(a["valor_aprovado"], 2)
    return list(agg.values())


def parse_sih_rd(regs: Iterable[dict], municipios: set[str], comp: str) -> list[dict]:
    agg: dict[tuple, dict] = {}
    for r in regs:
        ibge6 = str(_col(r, "MUNIC_MOV"))[:6]
        if ibge6 not in municipios:
            continue
        gestao = "E" if str(_col(r, "GESTOR_TP")).upper() == "E" else "M"  # VALIDAR
        chave = (ibge6, str(_col(r, "CNES")).zfill(7), str(_col(r, "PROC_REA")).zfill(10), gestao)
        a = agg.setdefault(chave, {
            "ibge6": ibge6, "competencia": comp, "cnes": chave[1], "procedimento": chave[2],
            "situacao": "aprovada", "gestao": gestao,
            "quantidade": 0, "valor": 0.0, "obitos": 0, "dias_permanencia": 0,
        })
        a["quantidade"] += 1
        a["valor"] += _num(_col(r, "VAL_TOT", default=0))
        a["obitos"] += int(_num(_col(r, "MORTE", default=0)))
        a["dias_permanencia"] += int(_num(_col(r, "DIAS_PERM", default=0)))
    for a in agg.values():
        a["valor"] = round(a["valor"], 2)
    return list(agg.values())


def parse_sih_er(regs: Iterable[dict], municipios: set[str], comp: str) -> list[dict]:
    """AIH rejeitadas: o arquivo ER não traz valor; o alerta estima pela média do CNES."""
    agg: dict[tuple, dict] = {}
    for r in regs:
        ibge6 = str(_col(r, "MUN_MOV", "MUNIC_MOV"))[:6]
        if ibge6 not in municipios:
            continue
        chave = (ibge6, str(_col(r, "CNES")).zfill(7), str(_col(r, "PROC_REA", default="0")).zfill(10))
        a = agg.setdefault(chave, {
            "ibge6": ibge6, "competencia": comp, "cnes": chave[1], "procedimento": chave[2],
            "situacao": "rejeitada", "gestao": "M",
            "quantidade": 0, "valor": 0.0, "obitos": 0, "dias_permanencia": 0,
        })
        a["quantidade"] += 1
    return list(agg.values())


def parse_cnes_ep(regs: Iterable[dict], municipios: set[str], comp: str) -> list[dict]:
    out = {}
    tipos = {"70": "eSF", "76": "eAP", "71": "eSB", "72": "eMulti"}  # códigos TIPO_EQP — VALIDAR tabela
    for r in regs:
        ibge6 = str(_col(r, "CODUFMUN"))[:6]
        if ibge6 not in municipios:
            continue
        ine = str(_col(r, "IDEQUIPE", "INE", "ID_EQUIPE", "SEQ_EQUIPE")).strip()
        if not ine:
            continue
        tipo_cod = str(_col(r, "TIPO_EQP")).strip()
        out[(ibge6, ine)] = {
            "ibge6": ibge6, "competencia": comp, "ine": ine,
            "cnes": str(_col(r, "CNES")).zfill(7),
            "tipo": tipos.get(tipo_cod, tipo_cod or "outra"),
            "ativa": not bool(str(_col(r, "DT_DESAT")).strip()),
        }
    return list(out.values())


def parse_cnes_pf(regs: Iterable[dict], municipios: set[str], comp: str) -> list[dict]:
    out = {}
    for r in regs:
        ibge6 = str(_col(r, "CODUFMUN"))[:6]
        if ibge6 not in municipios:
            continue
        cns = str(_col(r, "CNS_PROF")).strip()
        if not cns:
            continue
        ch = int(_num(_col(r, "HORAOUTR", default=0))) + int(_num(_col(r, "HORAHOSP", default=0))) \
            + int(_num(_col(r, "HORA_AMB", default=0)))
        row = {
            "ibge6": ibge6, "competencia": comp, "cnes": str(_col(r, "CNES")).zfill(7),
            # o arquivo PF não traz o INE; o vínculo com a equipe vem do Relatório de Pagamento APS
            "ine": str(_col(r, "INE", default="")).strip(), "cns_hash": db.sha_cns(cns),
            "cbo": str(_col(r, "CBO")).strip()[:6], "carga_horaria": ch,
        }
        k = (row["cnes"], row["ine"], row["cns_hash"], row["cbo"])
        if k in out:
            out[k]["carga_horaria"] += ch
        else:
            out[k] = row
    return list(out.values())


def parse_cnes_hb(regs: Iterable[dict], municipios: set[str], comp: str) -> list[dict]:
    out = {}
    for r in regs:
        ibge6 = str(_col(r, "CODUFMUN"))[:6]
        if ibge6 not in municipios:
            continue
        hab = str(_col(r, "SGRUPHAB")).strip().zfill(4)
        cnes = str(_col(r, "CNES")).zfill(7)
        out[(cnes, hab)] = {"ibge6": ibge6, "competencia": comp, "cnes": cnes, "habilitacao": hab}
    return list(out.values())


# ---------------------------------------------------------------- coletores

Leitor = Callable[[str, str], list[dict]]
Lister = Callable[[str], dict[str, int]]


class _ColetorDatasus(Coletor):
    """Escopo = UF. Uma competência só é 'completa' quando todos os arquivos esperados existem."""

    prefixos: dict[str, tuple[str, list[str], Callable]] = {}  # prefixo -> (tabela, chave, parser)
    janela_meses = 4

    def __init__(self, municipios, lister: Lister = listar, leitor: Leitor = baixar_e_ler):
        super().__init__(municipios)
        self._lister = lister
        self._leitor = leitor
        self._listas: dict[str, dict[str, int]] = {}

    def _lista(self, prefixo: str) -> dict[str, int]:
        if prefixo not in self._listas:
            self._listas[prefixo] = self._lister(prefixo)
        return self._listas[prefixo]

    def disponiveis(self, hoje: date) -> list[tuple[str, str]]:
        principal = next(iter(self.prefixos))
        alvos = []
        for uf in self.ufs:
            for comp in candidates(hoje, self.janela_meses):
                if arquivos_da_competencia(self._lista(principal), principal, uf, comp):
                    alvos.append((uf, comp))
        return alvos

    def baixar(self, escopo: str, competencia: str) -> Lote:
        lote = Lote()
        faltando = False
        for prefixo, (tabela, chave, parser) in self.prefixos.items():
            nomes = arquivos_da_competencia(self._lista(prefixo), prefixo, escopo, competencia)
            if not nomes:
                faltando = True
                continue
            regs: list[dict] = []
            for nome in nomes:
                if self._leitor is baixar_e_ler:
                    regs.extend(self._leitor(prefixo, nome, set(self.ibge6)))
                else:
                    regs.extend(self._leitor(prefixo, nome))
            lote.add(tabela, chave, parser(regs, self.ibge6, competencia))
        lote.status = "parcial" if faltando else "completa"
        return lote


class ColetorSIA(_ColetorDatasus):
    fonte = "sia"
    prefixos = {
        "PA": ("sia_producao", ["ibge6", "competencia", "cnes", "procedimento", "cbo", "gestao", "financiamento"], parse_sia),
    }


class ColetorSIH(_ColetorDatasus):
    fonte = "sih"
    prefixos = {
        "RD": ("sih_aih", ["ibge6", "competencia", "cnes", "procedimento", "situacao", "gestao"], parse_sih_rd),
        "ER": ("sih_aih", ["ibge6", "competencia", "cnes", "procedimento", "situacao", "gestao"], parse_sih_er),
    }


class ColetorCNES(_ColetorDatasus):
    fonte = "cnes"
    janela_meses = 2
    prefixos = {
        "EP": ("cnes_equipe", ["ibge6", "competencia", "ine"], parse_cnes_ep),
        "PF": ("cnes_profissional", ["ibge6", "competencia", "cnes", "ine", "cns_hash", "cbo"], parse_cnes_pf),
        "HB": ("cnes_habilitacao", ["ibge6", "competencia", "cnes", "habilitacao"], parse_cnes_hb),
    }
