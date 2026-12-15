"""Parsers dos coletores automáticos com payloads sintéticos no formato observado nos portais."""
from datetime import date

from saude_etl.collectors import aps_pagamento as aps
from saude_etl.collectors import fns, siops, sismac
from saude_etl.collectors import html_util as H

MUNS = [{"ibge6": "316990", "ibge7": "3169901", "uf": "MG", "nome": "Ubá"}]


# ---------------------------------------------------------------- FNS
def test_fns_escolhe_fundo_e_agrega_acoes():
    ent = [{"cpfCnpj": "111", "razaoSocial": "PREFEITURA MUNICIPAL"},
           {"cpfCnpj": "222", "razaoSocial": "FUNDO MUNICIPAL DE SAÚDE DE UBÁ"}]
    assert fns.escolher_fundo(ent) == "222"

    itens = [
        {"descricao": "INCENTIVO APS", "blocoPacto": {"nome": "MANUTENÇÃO"}, "componenteBloco": {"nome": "APS"},
         "valorTotal": 100, "valorDescontoTotal": 10, "valorLiquido": 90},
        {"descricao": "INCENTIVO APS", "blocoPacto": {"nome": "MANUTENÇÃO"}, "componenteBloco": {"nome": "APS"},
         "valorTotal": 50, "valorDescontoTotal": 0, "valorLiquido": 50},
    ]
    linhas = fns.parse_acoes(itens, "316990", 2026, date(2026, 12, 15))
    assert len(linhas) == 1 and linhas[0]["valor_liquido"] == 140 and linhas[0]["valor_desconto"] == 10


def test_fns_baixar_pagina_e_ignora_data_no_hash():
    chamadas = []

    def fake(url, params=None, timeout=None):
        chamadas.append((url.rsplit("/", 1)[-1], params.get("page")))
        if url.endswith("entidades"):
            return {"resultado": [{"cpfCnpj": "222", "razaoSocial": "FUNDO MUNICIPAL DE SAUDE"}]}
        n = 100 if params["page"] == 1 else 3
        return {"resultado": [{"descricao": f"A{params['page']}-{i}", "blocoPacto": {"nome": "B"},
                               "valorLiquido": 1} for i in range(n)]}

    c = fns.ColetorFNS(MUNS, fetch=fake)
    assert c.disponiveis(date(2026, 12, 15)) == [("316990", "202612")]
    l1 = c.baixar("316990", "202612")
    assert len(l1.tabelas["fns_acumulado"][1]) == 103
    assert ("detalhe-acao", 2) in chamadas
    c._hoje = date(2026, 12, 16)
    assert c.baixar("316990", "202612").hash() == l1.hash()


# ---------------------------------------------------------------- SIOPS
HTML_IND = """<table><tr><td>3.2</td><td>Participação da receita própria aplicada em ASPS</td><td>26,73</td></tr>
<tr><td>2.1</td><td>Despesa total com saúde por habitante</td><td>1.234,56</td></tr></table>"""
HTML_RREO = """<table>
<tr><td>TOTAL DAS RECEITAS RESULTANTES DE IMPOSTOS E TRANSFERÊNCIAS (II)</td>
    <td>100.000,00</td><td>110.000,00</td><td>90.000,00</td><td>81,82</td></tr>
<tr><td>VALOR APLICADO EM ASPS (XVI)</td><td>24.057,00</td><td>20.000,00</td><td>19.000,00</td></tr></table>"""


def test_siops_parsers():
    assert siops.parse_indicadores(HTML_IND) == {"3.2": 26.73, "2.1": 1234.56}
    assert siops.parse_rreo(HTML_RREO) == {"receita_base": 90000.0, "despesa_asps": 24057.0}
    assert siops.corpo(2026, "31", 5, "316990")["cmbPeriodo"] == "20"


def test_siops_rreo_com_marcadores_de_sinal():
    # formato real (Ubá 2025/6º bim): linhas do RREO começam com "(=)", "(-)"
    html = """<table>
<tr><td>TOTAL DAS RECEITAS RESULTANTES DE IMPOSTOS E TRANFERÊNCIAS CONSTITUCIONAIS E LEGAIS - (III) = (I) + (II)</td>
    <td>327.056.000,00</td><td>327.056.000,00</td><td>276.887.172,88</td><td>84,66</td></tr>
<tr><td>(-) Despesas Custeadas com Recursos Vinculados à Parcela do Percentual Mínimo (XIV)</td>
    <td>0,00</td><td>0,00</td><td>0,00</td></tr>
<tr><td>(=) VALOR APLICADO EM ASPS (XVI) = (XII - XIII - XIV - XV)</td>
    <td>74.026.674,90</td><td>72.943.293,29</td><td>65.800.772,03</td></tr></table>"""
    assert siops.parse_rreo(html) == {"receita_base": 276887172.88, "despesa_asps": 74026674.9}


def test_siops_bimestre_nao_transmitido_fica_vazio():
    class R:
        def __init__(self, t): self.content = t.encode("iso-8859-15")
    c = siops.ColetorSIOPS(MUNS, enviar=lambda url, **k: R("<table></table>"))
    lote = c.baixar("316990", "202605")
    assert lote.status == "vazio" and lote.total == 0
    c = siops.ColetorSIOPS(MUNS, enviar=lambda url, **k: R(HTML_IND if "consdetalhe" in url else HTML_RREO))
    lote = c.baixar("316990", "202605")
    linhas = lote.tabelas["siops_indicador"][1]
    assert linhas[0]["valor"] == 26.73 and linhas[0]["bimestre"] == 5


def test_html_util_numero_br():
    assert H.numero_br("R$ 1.234,56") == 1234.56
    assert H.numero_br("12%") == 12.0
    assert H.numero_br("texto") is None


# ---------------------------------------------------------------- Pagamento APS
DETALHE = {
    "qtTeto": 20, "qtCredenciado": 18, "qtHomologado": 18, "qtPagamento": 2,
    "dsClassificacaoQualidade": "BOM", "dsClassificacaoVinculo": "REGULAR",
    "vlPagamentoFixo": 36000, "vlPagamentoQualidade": 8000, "vlPagamentoVinculo": 4000,
    "vlAjuste": 0, "vlDesconto": 0, "vlTotal": 48000,
    "validacoesEquipes": [
        {"coEquipe": "1234567", "coTipoEquipe": 70, "codigoEstabelecimento": "2100001", "composicao": 100,
         "stPagamento": "S", "stEquipeAtiva": "S", "stSuspensaoProducao": "N", "nuCompCnes": "202610"},
        {"coEquipe": "1234568", "coTipoEquipe": 70, "codigoEstabelecimento": "2100001", "composicao": 100,
         "stPagamento": "S", "stEquipeAtiva": "S", "stSuspensaoProducao": "N", "nuCompCnes": "202610"},
        {"coEquipe": "1234569", "coTipoEquipe": 70, "codigoEstabelecimento": "2100002", "composicao": 80,
         "stPagamento": "N", "stEquipeAtiva": "S", "stSuspensaoProducao": "S",
         "stSuspensaoComposicaoProprc": "N", "nuCompCnes": "202610"},
    ],
}


def test_aps_parse_detalhado():
    p = aps.parse_detalhado(DETALHE, "316990", "202612", "EQUIPE DE SAÚDE DA FAMÍLIA - eSF", "PO 1")
    assert p["aps_componente"][0]["qt_pago"] == 2 and p["aps_componente"][0]["vl_total"] == 48000
    v = {x["ine"]: x for x in p["aps_equipe_validacao"]}
    assert v["0001234569"]["st_suspensao_producao"] == "S" and v["0001234569"]["tipo_equipe"] == "eSF"
    fixos = {x["ine"]: x for x in p["aps_pagamento"] if x["componente"] == "fixo"}
    assert fixos["0001234567"]["valor_pago"] == 18000
    assert fixos["0001234569"]["valor_pago"] == 0 and fixos["0001234569"]["situacao"] == "suspensa"
    assert fixos["0001234569"]["valor_potencial"] == 18000
    mun = {x["componente"]: x["valor_pago"] for x in p["aps_pagamento"] if x["ine"] == ""}
    assert mun == {"qualidade": 8000, "vinculo": 4000}


def test_aps_coletor_percorre_as_tres_rotas():
    def fake(url, params=None, timeout=None):
        if url.endswith("/financiamento/pagamento"):
            assert params["tipoRelatorio"] == "AGRUPADO" and params["coUf"] == "31"
            return {"agrupamentos": [{"coProcesso": 9, "nuParcela": "202612", "nuCompCnes": "202610",
                                      "listaPagamentoPlanoOrcamentario": [
                                          {"coSeqPlanoOrcamentario": 5, "dsPlanoOrcamentario": "PO eSF"}]}]}
        if url.endswith("componente-pagamento"):
            return [{"coComponentePagamento": 1, "dsComponentePagamento": "Saúde da Família",
                     "coProcessoValidacao": 7, "coProcessoPagamento": 8}]
        assert params["coProcessoValidacao"] == 7 and params["nuCompCnes"] == "202610"
        return DETALHE

    c = aps.ColetorAPSPagamento(MUNS, fetch=fake)
    assert c.disponiveis(date(2026, 12, 15))[-1] == ("316990", "202612")
    lote = c.baixar("316990", "202612")
    assert len(lote.tabelas["aps_equipe_validacao"][1]) == 3
    vazio = aps.ColetorAPSPagamento(MUNS, fetch=lambda url, **k: {"agrupamentos": []}).baixar("316990", "202612")
    assert vazio.status == "vazio"


def test_aps_modalidade():
    assert aps.modalidade("Equipe de Saúde Bucal") == "eSB"
    assert aps.modalidade("eMulti Ampliada") == "eMulti"
    assert aps.modalidade("Agentes Comunitários de Saúde") == "ACS"


def test_aps_valores_textuais_do_portal():
    # formato real observado em 15/12/2026: composição "100%" e situações por extenso
    assert aps._f("100%") == 100.0 and aps._f("87,5%") == 87.5 and aps._f("") == 0.0
    assert aps._sn("VÁLIDO") == "S" and aps._sn("INVÁLIDO") == "N"
    assert aps._sn("ATIVA") == "S" and aps._sn("INATIVA") == "N" and aps._sn("ATIVO") == "S"
    assert aps._sn("SUSPENSO") == "S" and aps._sn("NÃO SUSPENSO") == "N"
    assert aps._sn("NÃO") == "N" and aps._sn("SIM") == "S" and aps._sn(None) is None
    det = {"qtTeto": 54, "qtPagamento": 2, "vlPagamentoFixo": 20000, "vlTotal": 20000,
           "validacoesEquipes": [
               {"coEquipe": "0000275174", "coTipoEquipe": "70", "codigoEstabelecimento": "5371309",
                "composicao": "100%", "stPagamento": "VÁLIDO", "stEquipeAtiva": "ATIVA",
                "stSuspensaoProducao": "NÃO SUSPENSO", "nuCompCnes": "202510"},
               {"coEquipe": "0000275182", "coTipoEquipe": "70", "codigoEstabelecimento": "2148609",
                "composicao": "100%", "stPagamento": "INVÁLIDO", "stEquipeAtiva": "ATIVA",
                "stSuspensaoProducao": "SUSPENSO", "nuCompCnes": "202510"}]}
    p = aps.parse_detalhado(det, "316990", "202512", "Equipe de Saúde da Família - eSF", "eSF/eAP")
    v = {x["ine"]: x for x in p["aps_equipe_validacao"]}
    assert v["0000275174"]["composicao"] == 100.0 and v["0000275174"]["st_pagamento"] == "S"
    assert v["0000275182"]["st_suspensao_producao"] == "S"
    sit = {x["ine"]: x["situacao"] for x in p["aps_pagamento"] if x["ine"]}
    assert sit == {"0000275174": "paga", "0000275182": "suspensa"}


# ---------------------------------------------------------------- SISMAC
PAGINA = """<form id="frm"><input id="frm:filtroPesquisaMunicipio_input" name="frm:filtroPesquisaMunicipio_input"/>
<button id="frm:acaoPesquisarFiltroMunicipio"></button>
<input type="hidden" name="javax.faces.ViewState" id="j_id1:javax.faces.ViewState:0" value="abc123"/></form>"""
PARCIAL = """<?xml version='1.0' encoding='UTF-8'?><partial-response><changes>
<update id="frm"><![CDATA[<table><tr><td>Sem Incentivos</td><td>R$ 62.105.747,26</td></tr>
<tr><td>Incentivos</td><td>R$ 6.687.861,96</td></tr><tr><td>Teto MAC</td><td>R$ 68.793.609,22</td></tr></table>]]></update>
<update id="j_id1:javax.faces.ViewState:0"><![CDATA[xyz789]]></update></changes></partial-response>"""


def test_sismac_descobre_ids_e_viewstate():
    assert sismac.ids(PAGINA) == {"form": "frm", "auto": "frm:filtroPesquisaMunicipio",
                                  "botao": "frm:acaoPesquisarFiltroMunicipio"}
    assert sismac.view_state(PAGINA) == "abc123"
    assert sismac.view_state(PARCIAL) == "xyz789"


def test_sismac_ids_sem_prefixo_do_formulario():
    # formato real do portal (prependId=false): ids sem prefixo, formulário "formTemplate"
    pagina = """<form id="busca"></form><form id="formTemplate" method="post">
<input id="filtroPesquisaMunicipio_input" name="filtroPesquisaMunicipio_input"/>
<input id="filtroPesquisaMunicipio_hinput" name="filtroPesquisaMunicipio_hinput"/>
<button id="acaoPesquisarFiltroMunicipio"></button></form><form id="outro"></form>"""
    assert sismac.ids(pagina) == {"form": "formTemplate", "auto": "filtroPesquisaMunicipio",
                                  "botao": "acaoPesquisarFiltroMunicipio"}


def test_sismac_quadro1_e_coletor():
    q = sismac.parse_quadro1(PARCIAL)
    assert q == {"sem_incentivos": 62105747.26, "incentivos": 6687861.96, "teto_total": 68793609.22}
    c = sismac.ColetorSISMAC(MUNS, consulta=lambda ibge6: PARCIAL)
    (esc, comp), = c.disponiveis(date(2026, 12, 15))
    lote = c.baixar(esc, comp)
    mensal = lote.tabelas["mac_teto"][1][0]
    assert mensal["competencia"] == "202612" and mensal["teto_livre"] == round(62105747.26 / 12, 2)
    assert sismac.ColetorSISMAC(MUNS, consulta=lambda i: "<x/>").baixar(esc, comp).status == "vazio"
