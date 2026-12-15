"""Dados FICTÍCIOS para ver os painéis sem acesso às fontes.

Municípios com código IBGE iniciado por 99 (não existe UF 99), valores inventados.
Cada verificador tem pelo menos um caso que dispara. Nunca rodar em produção.
"""
from __future__ import annotations

import hashlib
import random
from datetime import date, timedelta

from . import db
from .competencia import shift, to_comp

TOKEN_DEMO = "demo-token"
TOKEN_PUBLICO_DEMO = "publico-demo"
SENHA_DEMO = "demo1234"  # só para os dados fictícios


def h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def carregar_demo(conn, hoje: date | None = None) -> dict:
    hoje = hoje or date.today()
    rnd = random.Random(42)
    atual = to_comp(hoje)
    c_aps = shift(atual, -1)          # parcela APS mais recente
    c_cnes = shift(atual, -2)
    c_mac = shift(atual, -3)          # SIA/SIH ~2-3 meses de defasagem
    municipios = [
        {"ibge6": "990001", "ibge7": "9900010", "nome": "Vale Verde (demo)", "uf": "MG", "populacao": 48210},
        {"ibge6": "990002", "ibge7": "9900020", "nome": "Serra Alta (demo)", "uf": "MG", "populacao": 21877},
        {"ibge6": "990003", "ibge7": "9900030", "nome": "Porto Claro (demo)", "uf": "SP", "populacao": 102344},
    ]
    for m in municipios:
        m.update(populacao_ano=hoje.year - 1, regiao_saude="Região Demo")
    db.upsert(conn, "municipio", municipios, ["ibge6"])

    org = conn.execute(
        "INSERT INTO organizacao (nome) VALUES ('Consultoria Demo') RETURNING id").fetchone()["id"]
    db.upsert(conn, "carteira", [{"organizacao_id": org, "ibge6": m["ibge6"]} for m in municipios],
              ["organizacao_id", "ibge6"])
    from .senhas import gerar_hash
    conn.execute(
        """INSERT INTO usuario (organizacao_id, email, nome, perfil, api_token_hash, senha_hash, troca_senha)
           VALUES (%s, 'demo@exemplo.org', 'Usuário Demo', 'admin', %s, %s, FALSE)
           ON CONFLICT (email) DO UPDATE SET organizacao_id = EXCLUDED.organizacao_id,
                                             api_token_hash = EXCLUDED.api_token_hash,
                                             senha_hash = EXCLUDED.senha_hash, troca_senha = FALSE""",
        (org, h(TOKEN_DEMO), gerar_hash(SENHA_DEMO)))
    conn.execute(
        """INSERT INTO token_publico (token_hash, organizacao_id, ibge6, descricao)
           VALUES (%s, %s, '990001', 'Conselho Municipal de Saúde (demo)')
           ON CONFLICT (token_hash) DO UPDATE SET organizacao_id = EXCLUDED.organizacao_id""",
        (h(TOKEN_PUBLICO_DEMO), org))

    db.upsert(conn, "aps_valor_referencia", [
        {"modalidade": "eSF", "valor_mensal": 18000, "norma": "valor fictício (demo)"},
        {"modalidade": "eAP", "valor_mensal": 9000, "norma": "valor fictício (demo)"},
        {"modalidade": "eSB", "valor_mensal": 4500, "norma": "valor fictício (demo)"},
        {"modalidade": "eMulti", "valor_mensal": 12000, "norma": "valor fictício (demo)"},
    ], ["modalidade"])

    fns, aps, eqs, profs, prod, sia, sih, teto, siops, emendas, valid = ([] for _ in range(11))
    for i, m in enumerate(municipios):
        ib = m["ibge6"]
        n_eq = 6 + i * 4
        # FNS: 12 meses; Serra Alta tem queda forte no último mês do PAB
        for k in range(12):
            comp = shift(atual, -k)
            for acao, base in (("Atenção Primária — custeio", 380000), ("MAC — teto", 520000),
                               ("Vigilância em Saúde", 60000), ("Assistência Farmacêutica", 45000)):
                v = base * (1 + i * 0.6) * rnd.uniform(0.93, 1.07)
                if ib == "990002" and k == 0 and acao.startswith("Atenção"):
                    v *= 0.55
                fns.append({"ibge6": ib, "competencia": comp, "bloco": "custeio", "acao": acao,
                            "componente": "", "valor": round(v, 2)})
        # equipes CNES e pagamento APS
        for e in range(n_eq):
            ine = f"{ib}{e:04d}"
            tipo = "eSB" if e % 4 == 3 else "eSF"
            eqs.append({"ibge6": ib, "competencia": c_cnes, "ine": ine, "cnes": f"99{ib[-3:]}{e % 3:02d}",
                        "tipo": tipo, "ativa": True})
            ref = 18000 if tipo == "eSF" else 4500
            sem_custeio = e == n_eq - 1                     # ALT-001
            if not sem_custeio:
                for comp_ in ("fixo", "qualidade"):
                    potencial = ref if comp_ == "fixo" else ref * 0.4
                    pago = potencial if not (e == 1 and comp_ == "qualidade") else potencial * 0.25
                    aps.append({"ibge6": ib, "competencia": c_aps, "ine": ine, "modalidade": tipo,
                                "componente": comp_, "valor_pago": round(pago, 2),
                                "valor_potencial": round(potencial, 2),
                                "situacao": "paga" if pago == potencial else "proporcional", "versao": "final"})
                # validação da parcela: equipe 2 com composição incompleta (ALT-003),
                # equipe 0 de Vale Verde suspensa por produção (ALT-013)
                suspensa = ib == "990001" and e == 0
                valid.append({"ibge6": ib, "competencia": c_aps, "ine": ine, "cnes": f"99{ib[-3:]}{e % 3:02d}",
                              "componente": tipo, "tipo_equipe": tipo, "composicao": 75 if e == 2 else 100,
                              "st_pagamento": "S", "st_equipe_ativa": "S",
                              "st_suspensao_producao": "S" if suspensa else "N", "st_suspensao_duplicidade": "N",
                              "st_suspensao_composicao": "N", "st_suspensao_orgao_controle": "N",
                              "comp_cnes": c_cnes})
            # profissionais: equipe 2 com médico de 20h (ALT-003)
            if tipo == "eSF":
                for cbo, ch in (("225142", 20 if e == 2 else 40), ("223565", 40), ("322245", 40), ("515105", 40)):
                    profs.append({"ibge6": ib, "competencia": c_cnes, "cnes": f"99{ib[-3:]}{e % 3:02d}",
                                  "ine": ine, "cns_hash": db.sha_cns(f"{ine}{cbo}"), "cbo": cbo, "carga_horaria": ch})
            else:
                profs.append({"ibge6": ib, "competencia": c_cnes, "cnes": f"99{ib[-3:]}{e % 3:02d}",
                              "ine": ine, "cns_hash": db.sha_cns(f"{ine}dent"), "cbo": "223208", "carga_horaria": 40})
            # produção: equipe 0 de Porto Claro sem produção há 3 meses (ALT-004)
            for k in range(3):
                regs = 0 if (ib == "990003" and e == 0) else rnd.randint(300, 900)
                prod.append({"ibge6": ib, "competencia": shift(c_cnes, -k), "ine": ine, "registros": regs})
        # MAC
        teto_livre = 400000 * (1 + i * 0.8)
        for k in range(3):
            comp = shift(c_mac, -k)
            fator = 0.6 if ib == "990001" else 0.95       # Vale Verde executa pouco (ALT-005)
            alvo = teto_livre * fator
            for cn in range(3):
                cnes = f"99{ib[-3:]}{cn:02d}"
                for proc, cbo in (("0301010072", "225125"), ("0202010503", "221205"), ("0211070041", "223810")):
                    apres = alvo / 9 * rnd.uniform(0.9, 1.1) * 0.7
                    glosa = 0.12 if (cn == 0 and ib == "990002") else 0.01    # ALT-006
                    sia.append({"ibge6": ib, "competencia": comp, "cnes": cnes, "procedimento": proc, "cbo": cbo,
                                "gestao": "M", "financiamento": "06", "qtd_apresentada": 100,
                                "qtd_aprovada": int(100 * (1 - glosa)), "valor_apresentado": round(apres, 2),
                                "valor_aprovado": round(apres * (1 - glosa), 2)})
                sih.append({"ibge6": ib, "competencia": comp, "cnes": cnes, "procedimento": "0303140151",
                            "situacao": "aprovada", "gestao": "M", "quantidade": 60,
                            "valor": round(alvo * 0.3 / 3, 2), "obitos": 2, "dias_permanencia": 300})
                if cn == 1 and k == 0:
                    sih.append({"ibge6": ib, "competencia": comp, "cnes": cnes, "procedimento": "0303140151",
                                "situacao": "rejeitada", "gestao": "M", "quantidade": 7 + i,
                                "valor": 0, "obitos": 0, "dias_permanencia": 0})                 # ALT-007
            teto.append({"ibge6": ib, "competencia": comp, "teto_livre": round(teto_livre, 2),
                         "incentivos": round(teto_livre * 0.3, 2)})
        # SIOPS: Porto Claro abaixo de 15% e Serra Alta com bimestre atrasado
        ano_s, bim_s = hoje.year, max(1, (hoje.month - 1) // 2)
        ultimo_bim = bim_s - (1 if ib == "990002" else 0)
        for b in range(1, max(ultimo_bim, 1) + 1):
            pct = 13.4 if ib == "990003" else 19.0 + rnd.uniform(-1, 1)
            receita = 30_000_000 * (1 + i) * b / 6
            siops.append({"ibge6": ib, "ano": ano_s, "bimestre": b, "indicador": "3.2", "valor": round(pct, 2),
                          "receita_base": round(receita, 2), "despesa_asps": round(receita * pct / 100, 2),
                          "transmitido_em": None})
        # emendas: uma parada há 90 dias
        emendas.append({"codigo": f"DEMO{ib}01", "ibge6": ib, "ano": hoje.year, "autor": "Parlamentar Demo",
                        "tipo": "Individual", "funcao": "Saúde", "empenhado": 500000, "liquidado": 0, "pago": 0,
                        "ultima_mudanca": hoje - timedelta(days=90)})
        emendas.append({"codigo": f"DEMO{ib}02", "ibge6": ib, "ano": hoje.year, "autor": "Bancada Demo",
                        "tipo": "Bancada", "funcao": "Saúde", "empenhado": 300000, "liquidado": 300000,
                        "pago": 300000, "ultima_mudanca": hoje - timedelta(days=10)})

    db.upsert(conn, "fns_repasse", fns, ["ibge6", "competencia", "bloco", "acao", "componente"])
    db.upsert(conn, "aps_pagamento", aps, ["ibge6", "competencia", "ine", "modalidade", "componente"])
    db.upsert(conn, "aps_equipe_validacao", valid, ["ibge6", "competencia", "ine"])
    db.upsert(conn, "cnes_equipe", eqs, ["ibge6", "competencia", "ine"])
    db.upsert(conn, "cnes_profissional", profs, ["ibge6", "competencia", "cnes", "ine", "cns_hash", "cbo"])
    db.upsert(conn, "aps_producao", prod, ["ibge6", "competencia", "ine"])
    db.upsert(conn, "sia_producao", sia, ["ibge6", "competencia", "cnes", "procedimento", "cbo", "gestao", "financiamento"])
    db.upsert(conn, "sih_aih", sih, ["ibge6", "competencia", "cnes", "procedimento", "situacao", "gestao"])
    db.upsert(conn, "mac_teto", teto, ["ibge6", "competencia"])
    db.upsert(conn, "siops_indicador", siops, ["ibge6", "ano", "bimestre", "indicador"])
    conn.execute("ALTER TABLE emenda DISABLE TRIGGER emenda_mudanca")
    db.upsert(conn, "emenda", emendas, ["codigo"])
    conn.execute("ALTER TABLE emenda ENABLE TRIGGER emenda_mudanca")

    # SIGTAP mínima: procedimento 0211070041 só pode ser feito por CBO 225265 (oftalmologista) → ALT-008
    sig = to_comp(hoje)
    db.upsert(conn, "sigtap_procedimento", [
        {"competencia": sig, "procedimento": "0301010072", "nome": "Consulta médica em atenção especializada", "valor_sa": 10},
        {"competencia": sig, "procedimento": "0211070041", "nome": "Procedimento demo com CBO restrito", "valor_sa": 25},
    ], ["competencia", "procedimento"])
    db.upsert(conn, "sigtap_proc_cbo", [
        {"competencia": sig, "procedimento": "0211070041", "cbo": "225265"},
    ], ["competencia", "procedimento", "cbo"])

    for f, comp, st in (("fns", atual, "completa"), ("aps_pag", c_aps, "completa"), ("cnes", c_cnes, "completa"),
                        ("sia", c_mac, "consolidando"), ("sih", c_mac, "consolidando"),
                        ("siops", f"{hoje.year}0{max(1, (hoje.month - 1) // 2)}", "completa"),
                        ("sigtap", sig, "completa"), ("emendas", f"{hoje.year}00", "completa")):
        db.mark_competencia(conn, f, "BR", comp, st, "demo", 0)

    from .rules import engine
    conn.commit()
    resumo = engine.executar(conn, hoje)
    return {"organizacao_id": org, "login": "demo@exemplo.org", "senha": SENHA_DEMO, "token_api": TOKEN_DEMO, "token_publico": TOKEN_PUBLICO_DEMO,
            "municipios": [m["ibge6"] for m in municipios], "alertas": resumo}
