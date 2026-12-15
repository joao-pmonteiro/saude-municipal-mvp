"""Relatório de Pagamento da APS (relatorioaps-prd.saude.gov.br), sem autenticação.

Rotas validadas em 15/12/2026 (Ubá/MG, coUf=31, coMunicipio=316990):
  GET /financiamento/pagamento?unidadeGeografica=MUNICIPIO&coUf=&coMunicipio=
        &nuParcelaInicio=AAAAMM&nuParcelaFim=AAAAMM&tipoRelatorio=AGRUPADO
      -> agrupamentos[]: coProcesso, nuParcela, nuCompCnes,
         listaPagamentoPlanoOrcamentario[]: coSeqPlanoOrcamentario, dsPlanoOrcamentario, vlTotalCusteio...
  GET /financiamento/pagamento/componente-pagamento?coProcesso=&coPlanoOrcamentario=
      -> [{coComponentePagamento, dsComponentePagamento, coProcessoValidacao, coProcessoPagamento,
           nuCompCnes, nuParcela}]
  GET /financiamento/pagamento/municipio/relatorio-detalhado?nuParcela&nuCompCnes&coMunicipio
        &coComponentePagamento&coProcesso&coProcessoPagamento&coProcessoValidacao&coPlanoOrcamentario
      -> totais do componente (qtTeto, qtCredenciado, qtHomologado, qtPagamento, classificações,
         vlPagamentoFixo, vlPagamentoQualidade, vlPagamentoVinculo, vlAjuste, vlDesconto, vlTotal)
         e validacoesEquipes[] (coEquipe = INE, situação e motivos de suspensão de cada equipe)

O relatório oficial não traz valor por equipe. Gravamos os totais oficiais em ``aps_componente`` e
a situação de cada equipe em ``aps_equipe_validacao``. Em ``aps_pagamento`` o componente fixo é
rateado igualmente entre as equipes pagas (estimativa), e uma equipe não paga aparece com valor
pago zero e valor potencial igual à média das pagas; qualidade e vínculo ficam no município (ine='').
"""
from __future__ import annotations

import unicodedata
from datetime import date

from ..competencia import shift
from .base import Coletor, Lote
from .http import get_json

BASE = "https://relatorioaps-prd.saude.gov.br"
TIMEOUT = 120
TIPOS = {"70": "eSF", "76": "eAP", "71": "eSB", "72": "eMulti"}


def _norm(s) -> str:
    return unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().upper().strip()


def _sn(v) -> str | None:
    """Normaliza os indicadores do portal para 'S'/'N'.

    O portal usa textos como "VÁLIDO"/"INVÁLIDO", "ATIVA"/"INATIVA", "ATIVO" e
    "SUSPENSO"/"NÃO SUSPENSO", além de S/N e SIM/NÃO.
    """
    if v is None or v == "":
        return None
    n = _norm(v)
    if n.startswith(("NAO", "IN", "N ")) or n in ("N", "FALSE", "0"):
        return "N"
    if n in ("S", "SIM", "TRUE", "1", "Y") or n.startswith(("VALID", "ATIV", "SUSPENS")):
        return "S"
    return "N"


def _f(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        s = str(v).strip().rstrip("%").strip()
        return float(s.replace(".", "").replace(",", ".")) if s else 0.0


def modalidade(componente: str) -> str:
    n = _norm(componente)
    if "SAUDE BUCAL" in n:
        return "eSB"
    if "MULTI" in n:
        return "eMulti"
    if "SAUDE DA FAMILIA" in n:
        return "eSF"
    if "ATENCAO PRIMARIA" in n and "EQUIPE" in n:
        return "eAP"
    if "AGENTE" in n and "COMUNITARIO" in n:
        return "ACS"
    return n.title()[:40] or "outro"


def _lista(payload, *chaves) -> list:
    if isinstance(payload, list):
        return payload
    for k in chaves:
        v = (payload or {}).get(k)
        if isinstance(v, list):
            return v
    return []


def parse_detalhado(det: dict, ibge6: str, parcela: str, componente: str, plano: str) -> dict:
    """Converte um relatório detalhado em linhas das três tabelas."""
    tot = det.get("totais") if isinstance(det.get("totais"), dict) else det
    equipes = _lista(det, "validacoesEquipes")
    mod = modalidade(componente)
    comp_row = {
        "ibge6": ibge6, "competencia": parcela, "componente": componente, "plano_orcamentario": plano,
        "qt_teto": int(_f(tot.get("qtTeto"))), "qt_credenciado": int(_f(tot.get("qtCredenciado"))),
        "qt_homologado": int(_f(tot.get("qtHomologado"))), "qt_pago": int(_f(tot.get("qtPagamento"))),
        "classificacao_qualidade": tot.get("dsClassificacaoQualidade"),
        "classificacao_vinculo": tot.get("dsClassificacaoVinculo"),
        "vl_fixo": _f(tot.get("vlPagamentoFixo")), "vl_qualidade": _f(tot.get("vlPagamentoQualidade")),
        "vl_vinculo": _f(tot.get("vlPagamentoVinculo")), "vl_ajuste": _f(tot.get("vlAjuste")),
        "vl_desconto": _f(tot.get("vlDesconto")), "vl_total": _f(tot.get("vlTotal")),
    }
    validacoes = []
    for e in equipes:
        ine = str(e.get("coEquipe") or "").strip()
        if not ine:
            continue
        validacoes.append({
            "ibge6": ibge6, "competencia": parcela, "ine": ine.zfill(10),
            "cnes": str(e.get("codigoEstabelecimento") or "").strip().zfill(7) or None,
            "componente": componente,
            "tipo_equipe": TIPOS.get(str(e.get("coTipoEquipe") or ""), mod),
            "composicao": _f(e.get("composicao")) if e.get("composicao") not in (None, "") else None,
            "st_pagamento": _sn(e.get("stPagamento")),
            "st_equipe_ativa": _sn(e.get("stEquipeAtiva")),
            "st_suspensao_producao": _sn(e.get("stSuspensaoProducao")),
            "st_suspensao_duplicidade": _sn(e.get("stSuspensaoDuplicidadeEsf")),
            "st_suspensao_composicao": _sn(e.get("stSuspensaoComposicaoProprc")),
            "st_suspensao_orgao_controle": _sn(e.get("stSuspensaoOrgControle")),
            "comp_cnes": str(e.get("nuCompCnes") or "")[:6] or None,
        })

    fixo = comp_row["vl_fixo"] + comp_row["vl_ajuste"] - comp_row["vl_desconto"]
    pagas = [v for v in validacoes if v["st_pagamento"] == "S"]
    pagamentos = []
    if validacoes:
        media = round(fixo / len(pagas), 2) if pagas else 0.0
        for v in validacoes:
            paga = v["st_pagamento"] == "S"
            susp = any(v[k] == "S" for k in ("st_suspensao_producao", "st_suspensao_duplicidade",
                                              "st_suspensao_composicao", "st_suspensao_orgao_controle"))
            pagamentos.append({
                "ibge6": ibge6, "competencia": parcela, "ine": v["ine"], "modalidade": v["tipo_equipe"],
                "componente": "fixo", "valor_pago": media if paga else 0.0, "valor_potencial": media,
                "situacao": "paga" if paga else ("suspensa" if susp else "nao_paga"), "versao": "final",
            })
    elif fixo:
        pagamentos.append({"ibge6": ibge6, "competencia": parcela, "ine": "", "modalidade": mod,
                           "componente": "fixo", "valor_pago": fixo, "valor_potencial": fixo,
                           "situacao": "paga", "versao": "final"})
    for nome, chave in (("qualidade", "vl_qualidade"), ("vinculo", "vl_vinculo")):
        if comp_row[chave]:
            pagamentos.append({"ibge6": ibge6, "competencia": parcela, "ine": "", "modalidade": mod,
                               "componente": nome, "valor_pago": comp_row[chave],
                               "valor_potencial": comp_row[chave], "situacao": "paga", "versao": "final"})
    return {"aps_componente": [comp_row], "aps_equipe_validacao": validacoes, "aps_pagamento": pagamentos}


def _somar(destino: dict, linhas: list[dict], chave: list[str], somar: tuple[str, ...] = ()) -> None:
    for l in linhas:
        k = tuple(l[c] for c in chave)
        if k in destino and somar:
            for c in somar:
                destino[k][c] = round(destino[k][c] + l[c], 2)
        else:
            destino[k] = dict(l)


CHAVES = {
    "aps_componente": ["ibge6", "competencia", "componente"],
    "aps_equipe_validacao": ["ibge6", "competencia", "ine"],
    "aps_pagamento": ["ibge6", "competencia", "ine", "modalidade", "componente"],
}


class ColetorAPSPagamento(Coletor):
    fonte = "aps_pag"

    def __init__(self, municipios, fetch=get_json):
        super().__init__(municipios)
        self._get = fetch
        self._uf = {m["ibge6"]: m["ibge7"][:2] for m in municipios}

    def disponiveis(self, hoje: date) -> list[tuple[str, str]]:
        # parcela do mês corrente (sai ao longo do mês) e as duas anteriores (reprocessamentos)
        atual = f"{hoje.year}{hoje.month:02d}"
        comps = [shift(atual, -2), shift(atual, -1), atual]
        return [(m["ibge6"], c) for m in self.municipios for c in comps]

    def baixar(self, escopo: str, competencia: str) -> Lote:
        g = lambda rota, **p: self._get(f"{BASE}{rota}", params=p, timeout=TIMEOUT)  # noqa: E731
        agr = g("/financiamento/pagamento", unidadeGeografica="MUNICIPIO", coUf=self._uf[escopo],
                coMunicipio=escopo, nuParcelaInicio=competencia, nuParcelaFim=competencia,
                tipoRelatorio="AGRUPADO")
        acum = {t: {} for t in CHAVES}
        for a in _lista(agr, "agrupamentos", "resultado"):
            for po in a.get("listaPagamentoPlanoOrcamentario") or []:
                cod_po = po.get("coSeqPlanoOrcamentario")
                comps = _lista(g("/financiamento/pagamento/componente-pagamento",
                                 coProcesso=a.get("coProcesso"), coPlanoOrcamentario=cod_po))
                for c in comps:
                    det = g("/financiamento/pagamento/municipio/relatorio-detalhado",
                            nuParcela=c.get("nuParcela") or a.get("nuParcela") or competencia,
                            nuCompCnes=c.get("nuCompCnes") or a.get("nuCompCnes"), coMunicipio=escopo,
                            coComponentePagamento=c.get("coComponentePagamento"), coProcesso=a.get("coProcesso"),
                            coProcessoPagamento=c.get("coProcessoPagamento"),
                            coProcessoValidacao=c.get("coProcessoValidacao"), coPlanoOrcamentario=cod_po)
                    if not isinstance(det, dict):
                        continue
                    partes = parse_detalhado(det, escopo, competencia, c.get("dsComponentePagamento") or "",
                                             po.get("dsPlanoOrcamentario") or "")
                    _somar(acum["aps_componente"], partes["aps_componente"], CHAVES["aps_componente"],
                           ("vl_fixo", "vl_qualidade", "vl_vinculo", "vl_ajuste", "vl_desconto", "vl_total"))
                    _somar(acum["aps_equipe_validacao"], partes["aps_equipe_validacao"], CHAVES["aps_equipe_validacao"])
                    _somar(acum["aps_pagamento"], partes["aps_pagamento"], CHAVES["aps_pagamento"],
                           ("valor_pago", "valor_potencial"))
        lote = Lote()
        if not any(acum.values()):
            lote.status = "vazio"  # parcela ainda não publicada
            return lote
        for t, linhas in acum.items():
            lote.add(t, CHAVES[t], list(linhas.values()))
        return lote
