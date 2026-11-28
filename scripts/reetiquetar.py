#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""reetiquetar.py - refaz o campo 'areas' (partindo nas divisas) de camadas já gravadas em data/, sem recalcular a origem.
Uso: py -3.12 scripts/reetiquetar.py [camada ...]   (sem argumento: todas do manifest)"""
import gzip, json, sys, time
from pathlib import Path
import geopandas as gpd
sys.path.insert(0, str(Path(__file__).resolve().parent))
import recortar as R

nomes = sys.argv[1:] or list(R.MANIFEST)
for nome in nomes:
    m = R.MANIFEST[nome]; t = time.time()
    feats = []
    for f in m["files"]:
        with gzip.open(R.DATA / f, "rt", encoding="utf-8") as fh:
            feats += json.load(fh)["features"]
    g = gpd.GeoDataFrame.from_features(feats, crs=R.CRS_GEO)
    n0 = len(g)
    g = R.rotular(g)
    simp = R.SIMPLIFICA_M.pop(nome, None)  # dado já simplificado na gravação original
    R.escrever(nome, g, m["fonte"], m["escopo"])
    if simp: R.SIMPLIFICA_M[nome] = simp
    print(f"[{nome}] {n0} -> {len(g)} feições ({time.time()-t:.0f}s)", flush=True)
