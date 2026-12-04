#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
publicar.py - prepara o site depois de caracterizar.py / caracterizar_docx.py:
  - data/resumo.json: indicadores-chave por área (painel comparativo e cards da home);
  - saida/<slug>/osint.json: cópia do OSINT da área (lido pela ficha.html);
  - data/regional/<slug>.json: painel regional (Noroeste 116/136, Grandes Bacias) agregado por município,
    a partir dos JSON municipais públicos do datageo-command (sem dado pessoal).
Uso: py -3.12 scripts/publicar.py
"""
import json, shutil, sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
REPO = Path(__file__).resolve().parent.parent
DGC = REPO.parent / "datageo-command" / "public" / "data"
SAIDA, DATA, OSINT = REPO / "saida", REPO / "data", REPO / "scripts" / "osint"


def g(d, *ks):
    for k in ks:
        d = d.get(k) if isinstance(d, dict) else None
    return d


def resumo():
    R = {}
    for f in sorted(SAIDA.glob("*/dados.json")):
        D = json.loads(f.read_text(encoding="utf-8")); ID = D["identificacao"]; s = ID["slug"]
        dec = D.get("declividade", {})
        o = OSINT / f"{s}.json"
        if o.exists():
            shutil.copy(o, f.parent / "osint.json")
        nf = sum(len(v) for v in json.loads(o.read_text(encoding="utf-8")).get("fatos", {}).values()) if o.exists() else 0
        R[s] = {"nome": ID["Manancial"], "tipo": ID["tipo"], "area_ha": ID["area_ha"], "n_municipios": len(ID["municipios"]),
                "municipio_principal": ID["NomeMunicipio"], "grande_bacia": ID.get("grande_bacia"),
                "floresta_pct": g(D, "uso_solo", "Floresta Nativa", "pct"),
                "agric_anual_pct": g(D, "uso_solo", "Agricultura Anual", "pct"),
                "pastagem_pct": g(D, "uso_solo", "Pastagem/Campo", "pct"),
                "app_ha": g(D, "conflito_app", "area_ha"), "app_pct": round(100 * (g(D, "conflito_app", "area_ha") or 0) / ID["area_ha"], 2),
                "decl_acima15_pct": round(sum(v["pct"] for k, v in dec.items() if k not in ("000a003", "003a008", "008a015")), 2) if dec else None,
                "hidro_km": g(D, "hidrografia", "km"), "nascentes": g(D, "nascentes", "n"),
                "estradas_km_km2": g(D, "estradas", "densidade_km_km2"), "cruzamentos": g(D, "escoamento", "cruzamentos_estrada_n"),
                "car_pct": g(D, "car", "pct_bacia_coberta"), "car_0_4_ha": g(D, "car", "por_modulos_fiscais", "0-4", "ha_na_bacia"),
                "caf": g(D, "caf", "n"), "caf_faixa": g(D, "caf", "faixa"), "exploracoes_pecuarias": g(D, "adapar_exploracoes", "n_pontos"), "exploracoes_pecuarias_faixa": g(D, "adapar_exploracoes", "faixa"),
                "outorgas": g(D, "outorgas_sigarh", "n"), "gd_solar_kw": g(D, "energia", "gd_solar_kw"),
                "prec_anual_mm": g(D, "clima", "era5_1991_2020", "prec_anual_mm"), "fatos_osint": nf,
                "docx": f"saida/{s}/{D['arquivos']['docx']}" if g(D, "arquivos", "docx") else None}
    (DATA / "resumo.json").write_text(json.dumps(R, ensure_ascii=False, indent=0), encoding="utf-8")
    print("resumo:", len(R), "áreas")


def regional():
    areas = json.loads((DATA / "areas_index.json").read_text(encoding="utf-8"))
    full = {f["properties"]["slug"]: f["properties"] for f in json.loads((DATA / "areas.geojson").read_text(encoding="utf-8"))["features"]}
    J = lambda n: json.loads((DGC / n).read_text(encoding="utf-8"))
    mi, af, cm, ps, mf, gt = (J(n).get("municipios", {}) for n in ["municipios-info.json", "aspectos-fisicos-pr.json", "car-municipios.json",
                                                                     "protecao-social-pr.json", "modulos-fiscais-pr.json", "getec-acomp-municipios.json"])
    ss = json.loads((REPO / "fontes" / "saude_saneamento_pr.json").read_text(encoding="utf-8")) if (REPO / "fontes" / "saude_saneamento_pr.json").exists() else {}
    esg = lambda c, k: (lambda e: round(100 * e.get(k, 0) / e["Total"], 1) if e.get("Total") else None)(ss.get("esgoto_2022", {}).get(c, {}))
    sih = lambda c: (lambda n: n if n == 0 or n >= 3 else None)(sum(ss.get("sih_cod6", {}).get(c[:6], {}).get("intestinais", {}).values())) if ss else None
    (DATA / "regional").mkdir(exist_ok=True)
    for a in [x for x in areas if x["tipo"] == "regional"]:
        linhas = []
        for m in full[a["slug"]]["municipios"]:
            c = m["cod"]; x = mi.get(c, {}); p = ps.get(c, {}); f_ = af.get(c, {})
            linhas.append({"cod": c, "nome": m["nome"], "ha_na_area": m["ha"], "pct_mun": m["pct_mun"],
                           "pop": g(x, "pop", "valor"), "vbp": g(x, "vbp", "valB"), "vbp_ano": g(x, "vbp", "anoB"),
                           "cad_familias": p.get("cad_familias"), "pbf_familias": p.get("pbf_familias"),
                           "car_imoveis": sum(cm.get(c, {}).get("n", []) or []) if isinstance(cm.get(c, {}).get("n"), list) else cm.get(c, {}).get("n"),
                           "modulo_fiscal_ha": mf.get(c, {}).get("mf"), "nascentes": f_.get("nascentes"), "drenagem_km": f_.get("drenKm"),
                           "alt_med": g(f_, "alt", "med"), "atendidos_idr": g(gt.get(c, {}), "publico", "atendido"),
                           "esgoto_rede_pct": esg(c, "Rede geral, rede pluvial ou fossa ligada à rede"), "fossa_rudimentar_pct": esg(c, "Fossa rudimentar ou buraco"),
                           "intern_intestinais_2021_2025": sih(c)})
        tot = {k: sum(l[k] or 0 for l in linhas) for k in ["ha_na_area", "pop", "vbp", "cad_familias", "pbf_familias", "car_imoveis", "nascentes", "drenagem_km", "atendidos_idr", "intern_intestinais_2021_2025"]}
        if not ss: tot["intern_intestinais_2021_2025"] = None  # sem a base do SIH: n.d., não 0
        # total = soma dos valores publicados: com os brutos, um único município "<3" no painel teria o valor revelado por subtração (LGPD)
        out = {"slug": a["slug"], "nome": a["nome"], "area_ha": a["area_ha"], "n_municipios": len(linhas), "totais": tot, "municipios": linhas,
               "fontes": "IBGE (população), SEAB/DERAL (VBP), MDS/SAGI (CadÚnico e Bolsa Família), SFB/SICAR (imóveis CAR), IAT e ALOS PALSAR (nascentes, drenagem, altitude), INCRA (módulo fiscal), IDR-Paraná (atendimentos GETEC), IBGE Censo 2022 (esgotamento), MS/DATASUS SIH (internações por doenças intestinais, A00-A09, 2021-2025; menos de 3 não publicado); agregação municipal pelo IDR-Paraná",
               "nota": ("Municípios da lista oficial da proposta de 136 municípios" if a["slug"] == "r-noroeste-136" else "Municípios com mais da metade da área dentro do recorte")
                       + "; a área do perímetro inclui partes de municípios que ficam de fora. Valores municipais inteiros, não ponderados pela fração dentro do recorte."
                       + " Internações: o total soma só os municípios publicados (contagens de 1 ou 2 aparecem como <3 e ficam fora)."}
        (DATA / "regional" / f"{a['slug']}.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        print("regional:", a["slug"], len(linhas), "municípios")


if __name__ == "__main__":
    resumo(); regional()
