#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
relevo.py - camadas derivadas do MDE ALOS PALSAR 12,5 m (local, H:) para as 31 bacias do PSH.

Por bacia (bbox + 500 m), reprojetado para SIRGAS 2000 / UTM 22S:
  - declividade (%) em classes ClDec (000a003 ... >100) e altimetria em faixas de 100 m (ClAlt), a 25 m,
    com sieve de 8 células (0,5 ha) para não fragmentar demais;
  - curvas de nível de 20 m (whitebox, MDE 25 m suavizado);
  - escoamento D8 a 30 m (adaptado de mapainterativo/scripts/escoamento.py): caminhos da enxurrada,
    estradas cortando a enxurrada e depressões.
Saída: data/{declividade,altimetria,curvas,escoamento__fluxo,escoamento__cruzamentos_estrada,escoamento__depressoes}.geojson_part-NNN.gz
       saida/<slug>/relevo/ (rasters intermediários + checagens.json)
Uso: py -3.12 scripts/relevo.py [--so slug1,slug2]
"""
import argparse, json, math, shutil, sys, time
from pathlib import Path
import numpy as np
import geopandas as gpd
import pandas as pd
import rasterio
import rasterio.features, rasterio.transform, rasterio.warp
from rasterio.features import shapes, sieve
from rasterio.warp import Resampling, reproject
from shapely.geometry import LineString, Point, shape
import whitebox

sys.path.insert(0, str(Path(__file__).resolve().parent))
import recortar as R  # noqa: E402  (escrever/rotular/manifest e as áreas)

sys.stdout.reconfigure(encoding="utf-8")
CRS_GEO, CRS_UTM = R.CRS_GEO, R.CRS_UTM
MDE = Path("H:/IDR-PARANA/GEOPROCESSAMENTO/MDE_PR_12_5m.tif")
FONTE = "MDE ALOS PALSAR RTC 12,5 m (ASF/JAXA), mosaico IDR-Paraná (MDE_PR_12_5m.tif)"
BUFFER_M, SIEVE_PX = 500, 8
DEC_BINS = [0, 3, 8, 15, 25, 45, 100, 1e9]
DEC_COD = ["000a003", "003a008", "008a015", "015a025", "025a045", "045a100", ">100"]
LIM_FINO_HA, LIM_CRUZ_HA, LIM_PRINC_HA = 1.0, 5.0, 10.0
DEPR_MIN_M, DEPR_MIN_HA = 0.3, 0.1
AVISO = "Calculado só pelo relevo (MDE ALOS 12,5 m reamostrado a 30 m); não considera bueiros, terraços nem drenagem de estrada. É um modelo, não um laudo."


def mde_bacia(geom_utm, res, out):
    minx, miny, maxx, maxy = geom_utm.buffer(BUFFER_M).bounds
    w, h = int(math.ceil((maxx - minx) / res)), int(math.ceil((maxy - miny) / res))
    tr = rasterio.transform.from_origin(minx, maxy, res, res)
    dst = np.full((h, w), -9999, "float32")
    with rasterio.open(MDE) as src:
        win_b = rasterio.warp.transform_bounds(CRS_UTM, src.crs, minx - 100, miny - 100, maxx + 100, maxy + 100)
        win = src.window(*win_b)
        arr = src.read(1, window=win).astype("float32")
        arr[arr == src.nodata] = -9999
        reproject(arr, dst, src_transform=src.window_transform(win), src_crs=src.crs, src_nodata=-9999,
                  dst_transform=tr, dst_crs=CRS_UTM, dst_nodata=-9999,
                  resampling=Resampling.average if res > 12.5 else Resampling.bilinear)
    if (dst == -9999).mean() > 0.01:
        raise RuntimeError("MDE com mais de 1% de nodata no recorte")
    p = out / f"mde_{int(res)}m.tif"
    with rasterio.open(p, "w", driver="GTiff", height=h, width=w, count=1, dtype="float32", crs=CRS_UTM,
                       transform=tr, nodata=-9999, compress="deflate") as d:
        d.write(dst, 1)
    return p


def poligonizar(classes, tr, rotulos, campo, geom_utm):
    cl = sieve(classes.astype("int16"), size=SIEVE_PX)
    geoms, vals = [], []
    for s, v in shapes(cl, mask=cl > 0, transform=tr):
        geoms.append(shape(s)); vals.append(int(v))
    g = gpd.GeoDataFrame({campo: [rotulos[v - 1] for v in vals]}, geometry=geoms, crs=CRS_UTM)
    g = g.dissolve(by=campo).reset_index().explode(index_parts=False)
    g["geometry"] = g.geometry.simplify(6).buffer(0)
    g = gpd.clip(g, geom_utm)
    return g[~g.geometry.is_empty & g.geom_type.isin(["Polygon", "MultiPolygon"])]


def classes_relevo(mde25, geom_utm):
    with rasterio.open(mde25) as r:
        z, tr = r.read(1), r.transform
    valido = z != -9999
    gy, gx = np.gradient(np.where(valido, z, np.nan), 25.0)
    dec = np.hypot(gx, gy) * 100
    cdec = np.where(valido, np.digitize(np.nan_to_num(dec, nan=0), DEC_BINS[1:-1]) + 1, 0)
    zmin = int(np.floor(np.nanmin(np.where(valido, z, np.nan)) / 100) * 100)
    zmax = int(np.ceil(np.nanmax(np.where(valido, z, np.nan)) / 100) * 100)
    faixas = list(range(zmin, zmax + 1, 100))
    rot_alt = [f"{a} a {b} m" for a, b in zip(faixas, faixas[1:])]
    calt = np.where(valido, np.clip(np.digitize(z, faixas[1:-1]) + 1, 1, len(rot_alt)), 0)
    dec_g = poligonizar(cdec, tr, DEC_COD, "ClDec", geom_utm)
    alt_g = poligonizar(calt, tr, rot_alt, "ClAlt", geom_utm)
    return dec_g, alt_g


def curvas(mde25, out, geom_utm, wbt):
    sm = str(out / "mde25_suave.tif"); shp = str(out / "curvas.shp")
    wbt.gaussian_filter(str(mde25), sm, sigma=1.5)
    wbt.contours_from_raster(sm, shp, interval=20.0, base=0.0, smooth=9, tolerance=5.0)
    g = gpd.read_file(shp).set_crs(CRS_UTM, allow_override=True)
    g = gpd.clip(g, geom_utm)
    g = g[~g.geometry.is_empty].rename(columns={"HEIGHT": "cota_m"})
    g["cota_m"] = g["cota_m"].round().astype(int)
    return g[["cota_m", "geometry"]]


def amostrar(path, pts):
    with rasterio.open(path) as r:
        v = np.array([x[0] for x in r.sample([(p.x, p.y) for p in pts])], dtype="float64")
        return np.where(v == r.nodata, np.nan, v) if r.nodata is not None else v


def vertice_montante(ln, p):
    d, acum, cs = ln.project(p), 0.0, list(ln.coords)
    for a, b in zip(cs, cs[1:]):
        seg = math.dist(a, b)
        if acum + seg >= d:
            return Point(a)
        acum += seg
    return Point(cs[-2] if len(cs) > 1 else cs[0])


def escoamento(mde30, out, geom_utm, hid_utm, est_utm, wbt, lim_fino):
    f = {k: str(out / f"{k}.tif") for k in ["burn", "breach", "cond", "fill", "d8", "acc", "fino", "strahler", "slope"]}
    rios = str(out / "hidro_utm.shp")
    linhas = hid_utm[["geometry"]].explode(index_parts=False)
    linhas[linhas.geom_type == "LineString"].to_file(rios)
    wbt.fill_burn(str(mde30), rios, f["burn"])
    wbt.breach_depressions_least_cost(f["burn"], f["breach"], dist=100, fill=True)
    wbt.fill_depressions(f["breach"], f["cond"], fix_flats=True)
    wbt.fill_depressions_wang_and_liu(str(mde30), f["fill"])
    wbt.d8_pointer(f["cond"], f["d8"])
    wbt.d8_flow_accumulation(f["d8"], f["acc"], out_type="catchment area", pntr=True)
    wbt.extract_streams(f["acc"], f["fino"], threshold=lim_fino * 1e4)
    wbt.strahler_stream_order(f["d8"], f["fino"], f["strahler"])
    wbt.slope(str(mde30), f["slope"], units="percent")
    shp = str(out / "fluxo_raw.shp")
    wbt.raster_streams_to_vector(f["strahler"], f["d8"], shp)
    for k in ["d8", "acc", "strahler", "slope", "fill"]:
        if not Path(f[k]).exists():
            raise RuntimeError(f"whitebox não gerou {k}")
    g = gpd.read_file(shp).set_crs(CRS_UTM, allow_override=True)
    g = g[g.geometry.notna() & ~g.geometry.is_empty].explode(index_parts=False).reset_index(drop=True)
    ai = amostrar(f["acc"], [Point(l.coords[0]) for l in g.geometry])
    af = amostrar(f["acc"], [Point(l.coords[-1]) for l in g.geometry])
    g["geometry"] = [LineString(l.coords[::-1]) if a > b else l for l, a, b in zip(g.geometry, ai, af)]
    i2 = amostrar(f["acc"], [Point(l.coords[0]) for l in g.geometry]); f2 = amostrar(f["acc"], [Point(l.coords[-1]) for l in g.geometry])
    pct_or = round(100 * float((~(f2 < i2)).mean()), 2) if len(g) else None
    pen = [Point(l.coords[-2]) if len(l.coords) > 2 else Point(l.coords[0]) for l in g.geometry]
    g["area_contrib_ha"] = np.round(amostrar(f["acc"], pen) / 1e4, 2)
    g["strahler"] = g["STRM_VAL"].astype(int)
    g = gpd.clip(g[["area_contrib_ha", "strahler", "geometry"]], geom_utm).explode(index_parts=False)
    g = g[g.geom_type == "LineString"].copy()
    g["geometry"] = g.geometry.simplify(5)
    fluxo = g[g.length > 0].reset_index(drop=True)
    # cruzamentos com estradas
    rows = []
    if not est_utm.empty and not fluxo.empty:
        i_fl, i_es = est_utm.sindex.query(fluxo.geometry, predicate="intersects")
        for a, b in zip(i_fl, i_es):
            ln = fluxo.geometry.iloc[a]
            inter = ln.intersection(est_utm.geometry.iloc[b])
            for p in getattr(inter, "geoms", [inter]):
                if p.geom_type == "Point":
                    rows.append({"_v": vertice_montante(ln, p), "geometry": p})
    cruz = gpd.GeoDataFrame(rows, geometry="geometry", crs=CRS_UTM) if rows else gpd.GeoDataFrame(columns=["geometry"], geometry="geometry", crs=CRS_UTM)
    if not cruz.empty:
        cruz["area_montante_ha"] = np.round(amostrar(f["acc"], cruz["_v"]) / 1e4, 2)
        cruz = cruz.drop(columns="_v")
        cruz = cruz[cruz.area_montante_ha >= LIM_CRUZ_HA].copy()
        cruz["_k"] = [(round(p.x / 30), round(p.y / 30)) for p in cruz.geometry]
        cruz = cruz.sort_values("area_montante_ha", ascending=False).drop_duplicates("_k").drop(columns="_k")
        cruz["declividade_pct"] = np.round(amostrar(f["slope"], cruz.geometry), 1)
    # depressões
    with rasterio.open(mde30) as a, rasterio.open(f["fill"]) as b:
        diff, tr = b.read(1) - a.read(1), a.transform
    mask = (diff > DEPR_MIN_M).astype("uint8")
    dep = gpd.GeoDataFrame(geometry=[shape(s) for s, v in shapes(mask, mask=mask.astype(bool), transform=tr) if v == 1], crs=CRS_UTM)
    if not dep.empty:
        dep = gpd.clip(dep, geom_utm).explode(index_parts=False)
        dep = dep[dep.geom_type == "Polygon"].copy()
        dep["area_ha"] = np.round(dep.area / 1e4, 2)
        dep = dep[dep.area_ha >= DEPR_MIN_HA].reset_index(drop=True)
        rot = rasterio.features.rasterize(((gm, i + 1) for i, gm in enumerate(dep.geometry)), out_shape=diff.shape, transform=tr, fill=0, dtype="int32")
        prof = np.zeros(len(dep) + 1)
        np.maximum.at(prof, rot.ravel(), np.where(diff > 0, diff, 0).ravel())
        dep["prof_max_m"] = np.round(prof[1:], 2)
    # checagem: rede principal calculada perto da hidrografia mapeada
    princ = fluxo[fluxo.area_contrib_ha >= LIM_PRINC_HA]
    perto = princ.geometry.intersection(hid_utm.buffer(60).union_all()).length.sum() if len(princ) and len(hid_utm) else 0
    ck = {"pct_linhas_orientadas": pct_or, "rede_principal_km": round(princ.length.sum() / 1e3, 1),
          "pct_rede_principal_ate_60m_hidro": round(100 * perto / princ.length.sum(), 1) if len(princ) else None,
          "n_linhas": len(fluxo), "n_cruzamentos": len(cruz), "n_depressoes": len(dep), "limiar_fino_ha": lim_fino}
    return fluxo, cruz, dep, ck


def processar(area, hid, est, wbt):
    out = R.REPO / "saida" / area.slug / "relevo"
    shutil.rmtree(out, ignore_errors=True); out.mkdir(parents=True)
    geom_utm = gpd.GeoSeries([area.geometry], crs=CRS_GEO).to_crs(CRS_UTM).iloc[0]
    m25 = mde_bacia(geom_utm, 25.0, out)
    dec, alt = classes_relevo(m25, geom_utm)
    cur = curvas(m25, out, geom_utm, wbt)
    m30 = mde_bacia(geom_utm, 30.0, out)
    sel = lambda g: g[g["areas"].str.split(";").map(lambda s: area.slug in s)].to_crs(CRS_UTM)
    area_ha = geom_utm.area / 1e4
    fl, cr, dp, ck = escoamento(m30, out, geom_utm, sel(hid), sel(est), wbt, LIM_FINO_HA if area_ha < 20000 else 3.0)
    soma = lambda g: round(float(g.area.sum() / 1e4), 1)
    ck.update({"slug": area.slug, "area_ha": round(area_ha, 1), "soma_declividade_ha": soma(dec), "soma_altimetria_ha": soma(alt),
               "n_curvas": len(cur)})
    ck["falhas"] = [k for k, ok in [("soma_dec", abs(ck["soma_declividade_ha"] - area_ha) / area_ha < .03),
                                    ("soma_alt", abs(ck["soma_altimetria_ha"] - area_ha) / area_ha < .03),
                                    ("orientacao", (ck["pct_linhas_orientadas"] or 0) >= 99),
                                    ("sem_linhas", ck["n_linhas"] > 0)] if not ok]
    (out / "checagens.json").write_text(json.dumps(ck, ensure_ascii=False, indent=1), encoding="utf-8")
    for p in out.glob("*.tif"):  # só o MDE 30 m fica (figuras); o resto é intermediário
        if p.name not in ("mde_30m.tif", "slope.tif"):
            p.unlink()
    return dec, alt, cur, fl, cr, dp, ck


def ler_camada(nome):
    import gzip
    feats = []
    for f in R.MANIFEST[nome]["files"]:
        with gzip.open(R.DATA / f, "rt", encoding="utf-8") as fh:
            feats += json.load(fh)["features"]
    return gpd.GeoDataFrame.from_features(feats, crs=CRS_GEO)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--so", default="", help="teste: processa só estas bacias e NÃO grava camadas")
    a = ap.parse_args()
    so = set(filter(None, a.so.split(",")))
    if so: print("modo teste (--so): camadas e relevo_checagens.json não são gravados")
    hid, est = ler_camada("hidrografia"), ler_camada("estradas")
    wbt = whitebox.WhiteboxTools(); wbt.set_verbose_mode(False)
    acc = {k: [] for k in ["declividade", "altimetria", "curvas", "escoamento__fluxo", "escoamento__cruzamentos_estrada", "escoamento__depressoes"]}
    cks, erros = [], {}
    alvo = [r for r in R.BACIAS.itertuples() if not so or r.slug in so]
    for i, area in enumerate(alvo, 1):
        t = time.time()
        try:
            res = processar(area, hid, est, wbt)
        except Exception as e:
            erros[area.slug] = f"{type(e).__name__}: {e}"; print(f"[{i}/{len(alvo)}] {area.slug}: ERRO {erros[area.slug]}"); continue
        for k, g in zip(acc, res[:6]):
            if len(g):
                acc[k].append(g.assign(origem=area.slug))  # bacias aninhadas: cada feição sabe de qual rodada veio
        cks.append(res[6])
        print(f"[{i}/{len(alvo)}] {area.slug}: {res[6]['n_linhas']} linhas, {res[6]['n_cruzamentos']} cruz., {res[6]['n_curvas']} curvas, falhas={res[6]['falhas']} ({time.time()-t:.0f}s)")
    fontes = {"declividade": FONTE + "; declividade em %, classes ZEE-PR/Embrapa",
              "altimetria": FONTE + "; faixas de 100 m", "curvas": FONTE + "; curvas de 20 m (MDE 25 m suavizado)",
              "escoamento__fluxo": AVISO, "escoamento__cruzamentos_estrada": AVISO + " Estradas: OpenStreetMap.", "escoamento__depressoes": AVISO}
    if not so:
        for k, lst in acc.items():
            if lst:
                g = gpd.GeoDataFrame(pd.concat(lst, ignore_index=True), crs=CRS_UTM).to_crs(CRS_GEO)
                R.escrever(k, R.rotular(g), fontes[k], "bacias")
    resumo = {"erros": erros, "com_falhas": {c["slug"]: c["falhas"] for c in cks if c["falhas"]}, "por_bacia": cks}
    if not so:
        (R.REPO / "saida" / "relevo_checagens.json").write_text(json.dumps(resumo, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in resumo.items() if k != "por_bacia"}, ensure_ascii=False, indent=1))
    if erros: sys.exit(1)


if __name__ == "__main__":
    main()
