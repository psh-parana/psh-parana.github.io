#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
areas.py - monta data/areas.geojson (mestre das áreas prioritárias do PSH) a partir de perimetros/*.shp.

Cada feição: slug (id estável), tipo (manancial | alta_demanda | regional), nome, grande_bacia,
sub_bacia, comite, prns, area_ha (UTM 22S), municipios [{cod, nome, ha, pct_area}], contem / contida_em.
Uso: py -3.12 scripts/areas.py
"""
import json, re, sys, unicodedata
from pathlib import Path
import geopandas as gpd
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
REPO = Path(__file__).resolve().parent.parent
GH = REPO.parent
P = REPO / "perimetros"
CRS_GEO, CRS_UTM = "EPSG:4674", "EPSG:31982"


def slug(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def ler(rel):
    g = gpd.read_file(P / rel)
    return (g.set_crs(CRS_GEO) if g.crs is None else g).to_crs(CRS_GEO)


def montar():
    rows = []
    man = ler("Bacias de Manacial/Bacias de Manacial.shp")
    for r in man.itertuples():
        rows.append({"slug": f"m{int(r.codigo):02d}-{slug(r.nomemananc)}", "tipo": "manancial", "codigo": int(r.codigo),
                     "nome": r.nomemananc, "grande_bacia": r.grandebaci, "sub_bacia": r.sub_bacia,
                     "comite": r.comitebh, "prns": r.prns, "geometry": r.geometry})
    alt = ler("Bacias de Alta Demanda Hidrica/BaciasAltaDemandaHidrica.shp")
    for i, r in enumerate(alt.itertuples(), 1):
        rows.append({"slug": f"a{i:02d}-{slug(r.nome)}", "tipo": "alta_demanda", "codigo": i, "nome": r.nome,
                     "grande_bacia": r.grandebaci, "sub_bacia": None, "comite": None, "prns": None, "geometry": r.geometry})
    gb = ler("Bacias Hidrográficas/BaciasHidrograficas.shp")
    rows.append({"slug": "r-grandes-bacias", "tipo": "regional", "codigo": None, "nome": "Grandes Bacias Prioritárias",
                 "grande_bacia": None, "sub_bacia": None, "comite": None, "prns": None, "geometry": gb.geometry.union_all()})
    n116 = ler("Noroeste Expandido_116municipios/NoroesteExpandido.shp")
    rows.append({"slug": "r-noroeste-116", "tipo": "regional", "codigo": None, "nome": "Noroeste Expandido (116 municípios)",
                 "grande_bacia": None, "sub_bacia": None, "comite": None, "prns": None, "geometry": n116.geometry.union_all()})
    n136 = ler("Noroeste Expandido_136municipios_ProposicaoSergio/NoroesteExpandido_ProposicaoSergio.shp")
    rows.append({"slug": "r-noroeste-136", "tipo": "regional", "codigo": None, "nome": "Noroeste Expandido (proposta de 136 municípios)",
                 "grande_bacia": None, "sub_bacia": None, "comite": None, "prns": None, "geometry": n136.geometry.union_all()})
    # painéis regionais com os municípios inteiros que têm área (mais de 1 ha) nas bacias de manancial e nas de alta demanda
    mun = gpd.read_file(GH / "datageo-command" / "public" / "data" / "municipios-pr.geojson").to_crs(CRS_GEO)
    for tp, sl, nm in [("manancial", "r-municipios-manancial", "Municípios das bacias de manancial"),
                       ("alta_demanda", "r-municipios-alta-demanda", "Municípios das bacias de alta demanda hídrica")]:
        u = gpd.GeoSeries([r["geometry"] for r in rows if r["tipo"] == tp], crs=CRS_GEO).make_valid().union_all()
        mu = mun.to_crs(CRS_UTM); uu = gpd.GeoSeries([u], crs=CRS_GEO).to_crs(CRS_UTM).iloc[0]
        sel = mun[mu.intersection(uu).area.values / 1e4 > 1]
        rows.append({"slug": sl, "tipo": "regional", "codigo": None, "nome": nm, "grande_bacia": None, "sub_bacia": None,
                     "comite": None, "prns": None, "geometry": sel.geometry.make_valid().union_all()})
    g = gpd.GeoDataFrame(rows, crs=CRS_GEO)
    g["geometry"] = g.geometry.make_valid()
    assert g["slug"].is_unique, g["slug"][g["slug"].duplicated()].tolist()
    return g


def enriquecer(g):
    mun = gpd.read_file(GH / "datageo-command" / "public" / "data" / "municipios-pr.geojson").to_crs(CRS_UTM)
    mun["ha_mun"] = mun.area / 1e4
    gu = g.to_crs(CRS_UTM)
    g["area_ha"] = (gu.area / 1e4).round(2)
    lst = []
    for geom in gu.geometry:
        m = mun[mun.intersects(geom)].copy()
        m["ha"] = m.geometry.intersection(geom).area / 1e4
        m = m[m["ha"] > 1].sort_values("ha", ascending=False)
        lst.append([{"cod": str(r.CD_MUN), "nome": r.NM_MUN, "ha": round(r.ha, 1), "pct_mun": round(100 * r.ha / r.ha_mun, 2)}
                    for r in m.itertuples()])
    # recortes regionais: só municípios com mais da metade da área dentro; o de 136 usa a lista codibge da própria camada
    cod136 = set(ler("Noroeste Expandido_136municipios_ProposicaoSergio/NoroesteExpandido_ProposicaoSergio.shp")["codibge"].astype(str))
    for i, s in enumerate(g["slug"]):
        if s == "r-noroeste-136":
            lst[i] = [m for m in lst[i] if m["cod"] in cod136]
        elif s.startswith("r-"):
            lst[i] = [m for m in lst[i] if m["pct_mun"] > 50]
    g["municipios"] = lst
    # aninhamento: A contém B se >50% de B está em A
    contem = {s: [] for s in g.slug}
    for i, a in gu.iterrows():
        for j, b in gu.iterrows():
            if i != j and a.geometry.intersection(b.geometry).area > .5 * b.geometry.area and g.tipo[i] != "regional":
                contem[g.slug[i]].append(g.slug[j])
    g["contem"] = [contem[s] for s in g.slug]
    g["contida_em"] = [[s for s, v in contem.items() if x in v] for x in g.slug]
    return g


def main():
    g = enriquecer(montar())
    out = REPO / "data" / "areas.geojson"
    gj = json.loads(g.to_json(drop_id=True))
    out.write_text(json.dumps(gj, ensure_ascii=False), encoding="utf-8")
    txt = out.read_text(encoding="utf-8")
    assert "Córrego" in txt and "Paraná" in txt, "UTF-8 perdido"
    # camadas do mapa: bacias (31) e os três perímetros regionais, cada um no próprio arquivo
    b = g[g.tipo != "regional"].copy()
    b["municipios"] = b["municipios"].map(lambda l: "; ".join(m["nome"] for m in l))
    b["contem"] = b["contem"].map("; ".join); b["contida_em"] = b["contida_em"].map("; ".join)
    b["areas"] = b["slug"]
    (REPO / "data" / "perimetros_bacias.geojson").write_text(b.to_json(drop_id=True, ensure_ascii=False), encoding="utf-8")
    regs = {"noroeste_116": ler("Noroeste Expandido_116municipios/NoroesteExpandido.shp").assign(areas="r-noroeste-116"),
            "noroeste_136": ler("Noroeste Expandido_136municipios_ProposicaoSergio/NoroesteExpandido_ProposicaoSergio.shp").assign(areas="r-noroeste-136"),
            "grandes_bacias": ler("Bacias Hidrográficas/BaciasHidrograficas.shp").assign(areas="r-grandes-bacias")}
    for k, s in [("municipios_manancial", "r-municipios-manancial"), ("municipios_alta_demanda", "r-municipios-alta-demanda")]:
        cods = {m["cod"] for m in g.loc[g.slug == s, "municipios"].iloc[0]}
        mun = gpd.read_file(GH / "datageo-command" / "public" / "data" / "municipios-pr.geojson").to_crs(CRS_GEO)
        regs[k] = mun[mun["CD_MUN"].astype(str).isin(cods)].rename(columns={"NM_MUN": "nome", "CD_MUN": "codibge"}).assign(areas=s)
    # contorno dos municípios para o mapa: município inteiro, marcado com todas as áreas que toca e a área (ha) dentro de cada uma
    mun = gpd.read_file(GH / "datageo-command" / "public" / "data" / "municipios-pr.geojson").to_crs(CRS_GEO)
    por_cod = {}
    for r in g.itertuples():
        for m in r.municipios:
            por_cod.setdefault(m["cod"], {})[r.slug] = m["ha"]
    mc = mun[mun["CD_MUN"].astype(str).isin(por_cod)].copy()
    mc["areas"] = mc["CD_MUN"].astype(str).map(lambda c: ";".join(sorted(por_cod[c])))
    mc["ha_areas"] = mc["CD_MUN"].astype(str).map(lambda c: json.dumps(por_cod[c], ensure_ascii=False))
    mc["geometry"] = mc.geometry.simplify(0.0005, preserve_topology=True)  # ~50 m, só desenho
    mc = mc[["CD_MUN", "NM_MUN", "areas", "ha_areas", "geometry"]]
    (REPO / "data" / "municipios_contorno.geojson").write_text(mc.to_json(drop_id=True, ensure_ascii=False), encoding="utf-8")
    print("municipios_contorno:", len(mc))
    for k, r in regs.items():
        r = r[[c for c in ["nome", "Nome", "codibge", "area_km2", "areas", "geometry"] if c in r.columns]].copy()
        r["geometry"] = r.geometry.simplify(0.0005, preserve_topology=True)  # só para o mapa (~50 m)
        (REPO / "data" / f"perimetro_{k}.geojson").write_text(r.to_json(drop_id=True, ensure_ascii=False), encoding="utf-8")
    idx = [{"slug": r.slug, "nome": r.nome, "tipo": r.tipo, "area_ha": r.area_ha, "bbox": [round(x, 4) for x in r.geometry.bounds],
            "municipios": [m["nome"] for m in r.municipios], "contem": r.contem, "contida_em": r.contida_em,
            "grande_bacia": r.grande_bacia, "comite": r.comite, "prns": r.prns} for r in g.itertuples()]
    limpa = lambda v: None if isinstance(v, float) and v != v else v  # NaN -> null
    idx = [{k: limpa(v) for k, v in d.items()} for d in idx]
    (REPO / "data" / "areas_index.json").write_text(json.dumps(idx, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    t = g.drop(columns="geometry")
    print(t[["slug", "tipo", "area_ha"]].assign(n_mun=t.municipios.map(len), contem=t.contem.map(len)).to_string())
    print("OK ->", out, f"{out.stat().st_size/1e6:.1f} MB")


if __name__ == "__main__":
    main()
