#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
saude_saneamento.py - esgotamento sanitário (IBGE, Censo 2022) e internações por doenças de veiculação hídrica
(DATASUS, SIH/SUS por município de residência) para os municípios do Paraná. Grava fontes/saude_saneamento_pr.json,
lido por caracterizar.py. Coleta sob demanda (sem atualização automática).

- Esgoto: SIDRA tabela 6805 (domicílios particulares permanentes ocupados por tipo de esgotamento sanitário, 2022).
- Saúde: TabNet sih/cnv/nrpr.def, internações por ano de processamento, Lista de Morbidade CID-10:
  doenças infecciosas intestinais (cólera, tifoide, shiguelose, amebíase, diarreia e gastroenterite, outras; A00-A09)
  e leptospirose (A27). Contagens municipais agregadas; sem dado individual.
Usa o cliente TabNet do repositório vizinho saude-parana (scripts/etl/tabnet.py).
Uso: py -3.12 scripts/saude_saneamento.py
"""
import json, sys
from pathlib import Path
import requests

sys.stdout.reconfigure(encoding="utf-8")
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO.parent / "saude-parana" / "scripts"))
from etl import tabnet  # noqa: E402

OUT = REPO / "fontes" / "saude_saneamento_pr.json"
ANOS = ["2021", "2022", "2023", "2024", "2025"]
GRUPOS = {"intestinais": ["1", "2", "3", "4", "5", "6"], "leptospirose": ["25", "26", "27"]}
SIDRA = "https://servicodados.ibge.gov.br/api/v3/agregados/6805"


def esgoto():
    meta = requests.get(f"{SIDRA}/metadados", timeout=60).json()
    var = next(v["id"] for v in meta["variaveis"] if "percentual" not in v["nome"].lower())
    cl = meta["classificacoes"][0]
    url = f"{SIDRA}/periodos/2022/variaveis/{var}?localidades=N6[N3[41]]&classificacao={cl['id']}[all]"
    out = {}
    for res in requests.get(url, timeout=120).json()[0]["resultados"]:
        cat = next(iter(res["classificacoes"][0]["categoria"].values()))
        for s in res["series"]:
            v = s["serie"]["2022"]
            out.setdefault(s["localidade"]["id"], {})[cat] = int(v) if v.isdigit() else 0
    if len(out) < 390:
        raise RuntimeError(f"SIDRA 6805: só {len(out)} municípios")
    return out


def sih():
    f = tabnet.baixar_formulario("sih/cnv/nrpr.def")
    arqs = [v for v in tabnet.ler_opcoes(f, "Arquivos").values() if v[4:6] in {a[2:] for a in ANOS}]
    assert len(arqs) == 12 * len(ANOS), f"SIH: {len(arqs)} competências, esperado {12 * len(ANOS)}"
    out = {}
    for g, cods in GRUPOS.items():
        csv = tabnet.consultar("sih/cnv/nrpr.def", {"Linha": "Município", "Coluna": "Ano_processamento", "Incremento": "Internações",
                                                     "Arquivos": arqs, "SLista_Morb__CID-10": cods, "zeradas": "exibirlz",
                                                     "formato": "table", "mostre": "Mostra"})
        for r in tabnet.parse_csv(csv):  # {cod6, nome, "2021": n | "-" ...}
            if r["cod6"]:
                out.setdefault(r["cod6"], {})[g] = {a: r[a] if isinstance(r.get(a), int) else 0 for a in ANOS}
    if len(out) < 390:
        raise RuntimeError(f"SIH: só {len(out)} municípios")
    return out


def main():
    e, s = esgoto(), sih()
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({"esgoto_2022": e, "sih_cod6": s, "anos_sih": ANOS,
                               "fonte_esgoto": "IBGE, Censo Demográfico 2022, SIDRA tabela 6805",
                               "fonte_sih": "Ministério da Saúde/DATASUS, SIH/SUS (TabNet), internações por município de residência, ano de processamento"},
                              ensure_ascii=False), encoding="utf-8")
    print("esgoto:", len(e), "municípios; SIH:", len(s), "municípios ->", OUT)


if __name__ == "__main__":
    main()
