import io
import zipfile
from datetime import date

from saude_etl.collectors import datasus, emendas, ibge, sigtap
from saude_etl.collectors.arquivo import ColetorArquivo
from saude_etl.collectors.base import Coletor, Lote
from saude_etl.competencia import candidates, shift
from saude_etl.rules.engine import carregar, siops_esperado

MUNS = [{"ibge6": "316990", "ibge7": "3169901", "uf": "MG", "nome": "Ubá"}]


def test_competencia():
    assert shift("202601", -1) == "202512"
    assert shift("202512", 1) == "202601"
    assert candidates(date(2026, 3, 10), 2) == ["202603", "202602", "202601"]


def test_siops_esperado():
    # 5º bimestre (set-out) vence 30 dias após 31/out
    assert siops_esperado(date(2026, 12, 14)) == (2026, 5)
    assert siops_esperado(date(2026, 11, 29)) == (2026, 4)
    assert siops_esperado(date(2026, 2, 10)) == (2025, 6)  # 6º bim vence em 30/jan
    assert siops_esperado(date(2026, 1, 20)) == (2025, 5)


def test_ibge_parse():
    payload = [{"id": 3169901, "nome": "Ubá",
                "microrregiao": {"mesorregiao": {"UF": {"sigla": "MG"}}}}]
    assert ibge.parse_municipios(payload) == [{"ibge6": "316990", "ibge7": "3169901", "nome": "Ubá", "uf": "MG"}]
    pop = [{"resultados": [{"series": [{"localidade": {"id": "3169901"}, "serie": {"2025": "118000"}}]}]}]
    assert ibge.parse_populacao(pop) == (2025, {"3169901": 118000})


def test_sia_agrega_e_filtra():
    regs = [
        {"PA_UFMUN": "316990", "PA_CODUNI": "2097095", "PA_PROC_ID": "0301010072", "PA_CBOCOD": "225125",
         "PA_GESTAO": "316990", "PA_TPFIN": "06", "PA_QTDPRO": 2, "PA_QTDAPR": 1, "PA_VALPRO": 20.0, "PA_VALAPR": 10.0},
        {"PA_UFMUN": "316990", "PA_CODUNI": "2097095", "PA_PROC_ID": "0301010072", "PA_CBOCOD": "225125",
         "PA_GESTAO": "316990", "PA_TPFIN": "06", "PA_QTDPRO": 1, "PA_QTDAPR": 1, "PA_VALPRO": 10.0, "PA_VALAPR": 10.0},
        {"PA_UFMUN": "310620", "PA_CODUNI": "1", "PA_PROC_ID": "1", "PA_GESTAO": "310000"},
    ]
    out = datasus.parse_sia(regs, {"316990"}, "202609")
    assert len(out) == 1
    r = out[0]
    assert (r["qtd_apresentada"], r["qtd_aprovada"], r["valor_apresentado"], r["valor_aprovado"]) == (3, 2, 30.0, 20.0)
    assert r["gestao"] == "M"


def test_cnes_pf_hash_cns():
    regs = [{"CODUFMUN": "316990", "CNES": "2097095", "CNS_PROF": "700000000000000", "CBO": "225142",
             "HORAOUTR": 0, "HORAHOSP": 0, "HORA_AMB": 40}]
    out = datasus.parse_cnes_pf(regs, {"316990"}, "202610")
    assert out[0]["carga_horaria"] == 40
    assert "700000000000000" not in str(out[0])


def test_datasus_monitor_detecta_arquivos():
    lista = {"PAMG2609.dbc": 1, "PAMG2609a.dbc": 1, "PASP2609.dbc": 1, "PAMG2608.dbc": 1}
    assert datasus.arquivos_da_competencia(lista, "PA", "MG", "202609") == ["PAMG2609.dbc", "PAMG2609a.dbc"]
    c = datasus.ColetorSIA(MUNS, lister=lambda p: lista, leitor=lambda p, n: [])
    assert ("MG", "202609") in c.disponiveis(date(2026, 12, 14))
    assert ("MG", "202608") in c.disponiveis(date(2026, 12, 14))


def test_ler_dbc_filtra_municipios(monkeypatch):
    import sys
    import types

    regs = [{"CODUFMUN": "316990", "CNES": "1"}, {"CODUFMUN": "310620", "CNES": "2"},
            {"PA_UFMUN": "316990", "PA_PROC_ID": "x"}, {"MUNIC_MOV": "", "CNES": "3"}]

    class DF:
        def to_dict(self, orient):
            return regs

    fake = types.SimpleNamespace(read_dbc=lambda caminho, encoding: DF())
    monkeypatch.setitem(sys.modules, "pyreaddbc", fake)
    assert len(datasus.ler_dbc("x.dbc")) == 4
    assert [r.get("CNES") or r.get("PA_PROC_ID") for r in datasus.ler_dbc("x.dbc", {"316990"})] == ["1", "x"]


def test_sigtap_zip():
    def tabela(nome, layout, linhas):
        return {f"{nome}.txt": "\n".join(linhas), f"{nome}_layout.txt": "Coluna,Tamanho,Inicio,Fim,Tipo\n" + layout}
    arquivos = {}
    arquivos.update(tabela("tb_procedimento", "CO_PROCEDIMENTO,10,1,10,VARCHAR2\nNO_PROCEDIMENTO,20,11,30,VARCHAR2\nVL_SA,5,31,35,NUMBER\n",
                           ["0301010072CONSULTA MEDICA     01000"]))
    arquivos.update(tabela("rl_procedimento_ocupacao", "CO_PROCEDIMENTO,10,1,10,VARCHAR2\nCO_OCUPACAO,6,11,16,CHAR\n",
                           ["0301010072225125"]))
    arquivos.update(tabela("rl_procedimento_habilitacao", "CO_PROCEDIMENTO,10,1,10,VARCHAR2\nCO_HABILITACAO,4,11,14,CHAR\n",
                           ["03010100720601"]))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, t in arquivos.items():
            z.writestr(n, t.encode("latin-1"))
    lote = sigtap.parse_zip(buf.getvalue(), "202612")
    proc = lote.tabelas["sigtap_procedimento"][1][0]
    assert proc == {"competencia": "202612", "procedimento": "0301010072", "nome": "CONSULTA MEDICA", "valor_sa": 10.0}
    assert lote.tabelas["sigtap_proc_cbo"][1][0]["cbo"] == "225125"
    assert lote.tabelas["sigtap_proc_habilitacao"][1][0]["habilitacao"] == "0601"


def test_emendas_parse():
    itens = [
        {"codigoEmenda": "202612345678", "localidadeDoGasto": "UBÁ - MG", "funcao": "Saúde",
         "nomeAutor": "Fulano", "tipoEmenda": "Emenda Individual",
         "valorEmpenhado": "1.234,56", "valorLiquidado": "0,00", "valorPago": "0,00"},
        {"codigoEmenda": "x", "localidadeDoGasto": "UBÁ - MG", "funcao": "Educação"},
    ]
    out = emendas.parse_emendas(itens, MUNS, 2026)
    assert len(out) == 1 and out[0]["ibge6"] == "316990" and out[0]["empenhado"] == 1234.56


def test_importador_csv(tmp_path):
    (tmp_path / "fns_MG_202612.csv").write_text(
        "ibge6;competencia;bloco;acao;componente;valor\n3169901;202612;custeio;APS;;1.500,25\n999999;202612;custeio;APS;;1\n",
        encoding="utf-8")
    c = ColetorArquivo(MUNS, "fns", str(tmp_path))
    assert c.disponiveis(date(2026, 12, 14)) == [("MG", "202612")]
    lote = c.baixar("MG", "202612")
    linhas = lote.tabelas["fns_repasse"][1]
    assert linhas == [{"ibge6": "316990", "competencia": "202612", "bloco": "custeio", "acao": "APS",
                       "componente": "", "valor": 1500.25}]


def test_catalogo_tem_13_regras_com_campos():
    regras = carregar()
    assert len(regras) == 13
    for r in regras:
        assert r.id.startswith("ALT-") and r.severidade in {"critica", "alta", "media"}
        for campo in ("ibge6", "entidade", "competencia", "valor_risco", "mensagem"):
            assert campo in r.sql


def test_lote_hash_estavel():
    a, b = Lote(), Lote()
    a.add("t", ["k"], [{"k": 1, "v": 2}])
    b.add("t", ["k"], [{"v": 2, "k": 1}])
    assert a.hash() == b.hash()
