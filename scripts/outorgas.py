#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
outorgas.py - camadas do mapa 'outorgas_sigarh' (SIGARH) e 'licencas_ambientais' (SIA/SGA), ambas do IAT/GeoPR, a partir das
consultas que caracterizar.py guarda em saida/<slug>/cache/geopr_{sigarh,licencas}_*.json. Rodar depois de caracterizar.py.
LGPD: lista de campos permitidos; requerente, empreendimento, razão social e protocolo não entram.
Uso: py -3.12 scripts/outorgas.py
"""
import json, sys
from pathlib import Path
import geopandas as gpd
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from caracterizar import sigarh_vazao  # noqa: E402
import recortar as R  # noqa: E402

CAMPOS = {"nm_tipo_interferencia": "tipo", "desc_finalidades": "finalidades", "st_portaria": "situacao", "nm_tipo_documento": "documento",
          "nr_portaria": "portaria", "dt_vencimento": "vencimento", "nm_cnae": "cnae", "nm_tipo_corpo_hidrico": "corpo_hidrico",
          "nm_corpo_hidrico_popular": "nome_corpo_hidrico", "nm_municipio": "municipio", "nm_bacia_hidrografica": "bacia_hidrografica"}


LIC = {"desc_modalidade": "modalidade", "desc_grupo_atividade": "grupo", "desc_atividade": "atividade", "nome_municipio": "municipio",
       "dt_emissao": "emissao", "dt_validade": "validade"}


def ler(nome):
    feats = []
    for f in REPO.glob(f"saida/*/cache/geopr_{nome}_*.json"):
        feats += json.loads(f.read_text(encoding="utf-8")).get("features", [])
    g = gpd.GeoDataFrame.from_features(feats, crs="EPSG:4674")
    return g[g.geometry.notna()].drop_duplicates("objectid")


def licencas():
    g = ler("licencas")
    for c in ("dt_emissao", "dt_validade"):
        if c in g:
            g[c] = pd.to_datetime(pd.to_numeric(g[c], errors="coerce"), unit="ms", errors="coerce")
    g["vigente"] = g["dt_validade"].ge(pd.Timestamp.now()).map({True: "Sim", False: "Não"}) if "dt_validade" in g else None
    for c in ("dt_emissao", "dt_validade"):
        if c in g:
            g[c] = g[c].dt.strftime("%Y-%m-%d")
    g = g[[c for c in LIC if c in g] + ["vigente", "geometry"]].rename(columns=LIC)
    print("licenças únicas:", len(g))
    R.escrever("licencas_ambientais", R.rotular(R.recortar(g, "bacias")), "IAT, licenças ambientais SIA/SGA (GeoPR); tratamento IDR-Paraná. Sem razão social nem protocolo.", "bacias")


def main():
    licencas()
    g = ler("sigarh")
    g["vazao_max_m3h"] = sigarh_vazao(g).round(2)
    if "dt_vencimento" in g:
        g["dt_vencimento"] = pd.to_datetime(g["dt_vencimento"], unit="ms", errors="coerce").dt.strftime("%Y-%m-%d")
    g = g[[c for c in CAMPOS if c in g] + ["vazao_max_m3h", "geometry"]].rename(columns=CAMPOS)
    print("outorgas únicas:", len(g))
    R.escrever("outorgas_sigarh", R.rotular(R.recortar(g, "bacias")), "IAT, SIGARH (GeoPR, serviço outorgas_sigarh); tratamento IDR-Paraná. Sem requerente nem empreendimento.", "bacias")


if __name__ == "__main__":
    main()
