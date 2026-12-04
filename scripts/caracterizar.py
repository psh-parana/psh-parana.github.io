#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
caracterizar.py - pré-diagnóstico reprodutível de uma área prioritária do PSH (generaliza
mapainterativo/scripts/caracterizar_bacia.py, feito para a bacia do Ribeirão Araras).

Uso:  py -3.12 scripts/caracterizar.py --slug m17-ribeirao-araras   (ou --todas)  [--sem-api] [--sem-figuras]
Saída: saida/<slug>/dados.json, perimetro.geojson, figuras/*.png
Depois: py -3.12 scripts/caracterizar_docx.py saida/<slug>

Camadas: data/manifest.json (recortar.py e relevo.py). Contexto municipal: datageo-command/public/data,
censo-parana, vbp-parana, precos-de-terras, emprego-agro-parana (repositórios vizinhos), IBGE SIDRA,
IDR-Paraná (médias históricas), ERA5-Land (Open-Meteo), GeoPR (outorgas SIGARH, por geometria).
LGPD: bases privadas do datageo-command entram SÓ como contagens/áreas; nenhum nome, CPF, CNPJ ou ponto.
"""
import argparse, csv, gzip, json, math, re, sys, time, unicodedata, datetime as dt
from collections import Counter, defaultdict
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import requests
from shapely.geometry import Point

sys.stdout.reconfigure(encoding="utf-8")
REPO = Path(__file__).resolve().parent.parent
GH = REPO.parent
DATA = REPO / "data"
DGC = GH / "datageo-command" / "public" / "data"
PRIV = GH / "datageo-command" / "data" / "privado"
CRS_GEO, CRS_UTM = "EPSG:4674", "EPSG:31982"
HOJE = dt.date.today().isoformat()
MAN = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
AREAS = gpd.read_file(DATA / "areas.geojson").to_crs(CRS_GEO)
MIN_AGREG = 3
UA = {"User-Agent": "psh-parana-prediagnostico/1.0"}


# ---------------------------------------------------------------- util
def slug(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def r2(x):
    return round(float(x), 2)


def pct_table(d, total):
    return {k: {"ha": r2(v), "pct": r2(100 * v / total) if total else 0} for k, v in sorted(d.items(), key=lambda kv: -kv[1])}


_CACHE_CAMADA = {}


def camada(nome, slug_area):
    """Feições da camada (manifest) cujo campo 'areas' contém o slug."""
    if nome not in MAN:
        return gpd.GeoDataFrame(geometry=[], crs=CRS_GEO)
    if nome not in _CACHE_CAMADA:
        feats = []
        for f in MAN[nome]["files"]:
            with gzip.open(DATA / f, "rt", encoding="utf-8") as fh:
                feats += json.load(fh)["features"]
        _CACHE_CAMADA[nome] = gpd.GeoDataFrame.from_features(feats, crs=CRS_GEO) if feats else gpd.GeoDataFrame(geometry=[], crs=CRS_GEO)
    g = _CACHE_CAMADA[nome]
    if g.empty:
        return g
    if "origem" in g.columns:  # camadas do relevo: só a rodada desta bacia (evita contar em dobro nas aninhadas)
        return g[g["origem"] == slug_area].copy()
    return g[g["areas"].str.split(";").map(lambda s: slug_area in s)].copy()


def clip_polys(g, per):
    if g.empty:
        return g
    gg = gpd.clip(g, per)
    gg = gg[~gg.geometry.is_empty].copy()
    gg["ha_bacia"] = gg.to_crs(CRS_UTM).area / 1e4
    return gg


def km(g):
    return float(g.to_crs(CRS_UTM).length.sum() / 1e3) if len(g) else 0.0


def cached_get(cache, name, url, timeout=240, tries=3, params=None):
    f = cache / name
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    for i in range(tries):
        try:
            r = requests.get(url, params=params, timeout=timeout, headers=UA)
            if r.status_code == 200 and r.text.strip():
                f.write_text(r.text, encoding="utf-8")
                return r.json()
            print(f"  [api] {name}: http {r.status_code} (tentativa {i+1})")
        except Exception as e:
            print(f"  [api] {name}: {e} (tentativa {i+1})")
        time.sleep(3)
    return None


def sidra(cache, name, agregado, periodos, variaveis, cod, classificacao=None):
    url = (f"https://servicodados.ibge.gov.br/api/v3/agregados/{agregado}/periodos/{periodos}"
           f"/variaveis/{variaveis}?localidades=N6[{cod}]")
    if classificacao:
        url += f"&classificacao={classificacao}"
    d = cached_get(cache, f"sidra_{name}_{cod}.json", url)
    out = {}
    for agg in d or []:
        for r in agg["resultados"]:
            cls = " / ".join(v for c in r["classificacoes"] for v in c["categoria"].values()) or "Total"
            for s in r["series"]:
                out.setdefault(agg["variavel"], {})[cls] = s["serie"]
    return out


def pontos_packed(arq, per_geom, campos_ok):
    """Lê arquivo privado empacotado (campos + p[]) e devolve DataFrame só com campos_ok e só dentro do perímetro."""
    f = PRIV / arq
    if not f.exists():
        return None, None
    d = json.load(gzip.open(f, "rt", encoding="utf-8") if arq.endswith(".gz") else open(f, encoding="utf-8"))
    if d.get("campos"):
        df = pd.DataFrame(d["p"], columns=d["campos"])
        x, y = "lon", "lat"
    else:
        df = pd.DataFrame(d["p"]); x, y = "x", "y"
    minx, miny, maxx, maxy = per_geom.bounds
    df = df[(df[x] >= minx) & (df[x] <= maxx) & (df[y] >= miny) & (df[y] <= maxy)]
    if len(df):
        gs = gpd.GeoSeries(gpd.points_from_xy(df[x], df[y]), crs=CRS_GEO)
        df = df[gs.within(per_geom).values]
    return df[[c for c in campos_ok if c in df.columns]].copy(), d


def geojson_priv(arq, per_geom):
    f = PRIV / arq
    if not f.exists():
        return gpd.GeoDataFrame(geometry=[], crs=CRS_GEO)
    g = gpd.read_file(f).to_crs(CRS_GEO)
    return g[g.within(per_geom)]


def arcgis_query(cache, nome, servico, per_geom, layer=0, dentro=True):
    """Consulta GeoPR (ArcGIS REST) pelo envelope e filtra localmente pelo perímetro (dentro=False: só intersecta, p/ polígonos)."""
    minx, miny, maxx, maxy = per_geom.bounds
    url = f"https://geopr.iat.pr.gov.br/server/rest/services/00_PUBLICACOES/{servico}/MapServer/{layer}/query"
    feats, off = [], 0
    while True:
        p = {"geometry": f"{minx},{miny},{maxx},{maxy}", "geometryType": "esriGeometryEnvelope", "inSR": 4674, "outSR": 4674,
             "spatialRel": "esriSpatialRelIntersects", "outFields": "*", "f": "geojson", "resultOffset": off, "resultRecordCount": 2000}
        d = cached_get(cache, f"geopr_{nome}_{off}.json", url, params=p, timeout=120)
        if d is None or "error" in d:
            raise RuntimeError(f"GeoPR {servico} não respondeu (offset {off})")
        fs = d.get("features", [])
        feats += fs
        if not fs or not (d.get("exceededTransferLimit") or d.get("properties", {}).get("exceededTransferLimit")):
            break
        off += len(fs)
    if not feats:
        return gpd.GeoDataFrame(geometry=[], crs=CRS_GEO)
    g = gpd.GeoDataFrame.from_features(feats, crs=CRS_GEO)
    g = g[g.geometry.notna()]
    return g[g.within(per_geom)] if dentro else g[g.intersects(per_geom)]


# ---------------------------------------------------------------- coleta
def sem_nan(v):
    """NaN/inf viram None (JSON válido)."""
    if isinstance(v, float) and not math.isfinite(v): return None
    if isinstance(v, dict): return {k: sem_nan(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)): return [sem_nan(x) for x in v]
    return v


def identificacao(area, per):
    pu = per.to_crs(CRS_UTM)
    A = float(pu.area.iloc[0]); P = float(pu.length.iloc[0])
    c = pu.centroid.to_crs(CRS_GEO).iloc[0]
    minx, miny, maxx, maxy = per.total_bounds
    muns = area["municipios"] if isinstance(area["municipios"], list) else json.loads(area["municipios"])
    return {"slug": area["slug"], "Manancial": area["nome"], "tipo": area["tipo"], "codigo_psh": area.get("codigo"),
            "grande_bacia": area.get("grande_bacia"), "sub_bacia": area.get("sub_bacia"), "comite": area.get("comite"),
            "prns": area.get("prns"), "contem": area.get("contem"), "contida_em": area.get("contida_em"),
            "municipios": muns, "NomeMunicipio": muns[0]["nome"], "CodIBGE": muns[0]["cod"],
            "area_ha": r2(A / 1e4), "perimetro_km": r2(P / 1e3), "centroide": {"lat": r2(c.y), "lon": r2(c.x)},
            "bbox": [r2(minx), r2(miny), r2(maxx), r2(maxy)], "kc_gravelius": r2(0.28 * P / math.sqrt(A)),
            "extensao_ns_km": r2((maxy - miny) * 111.0), "extensao_eo_km": r2((maxx - minx) * 111.0 * math.cos(math.radians(c.y)))}


def coletar_camadas(s, per, per_geom, D, L, total, cache, sem_api):
    def lay(nome):
        g = camada(nome, s); L[nome] = g; return g
    def lin(nome):
        g = lay(nome); return gpd.clip(g, per) if len(g) else g
    def pts(nome):
        g = lay(nome); return g[g.within(per_geom)] if len(g) else g
    uso = clip_polys(lay("uso_solo"), per)
    D["uso_solo"] = pct_table(uso.groupby("NIVEL_II")["ha_bacia"].sum().to_dict(), total) if len(uso) else {}
    for k, campo in [("declividade", "ClDec"), ("altimetria", "ClAlt")]:
        g = clip_polys(lay(k), per)
        D[k] = pct_table(g.groupby(campo)["ha_bacia"].sum().to_dict(), total) if len(g) else {}
    if D["altimetria"]:  # ordem natural das faixas
        D["altimetria"] = dict(sorted(D["altimetria"].items(), key=lambda kv: int(kv[0].split()[0])))
    sol = clip_polys(lay("solos"), per)
    D["solos"] = {"classes": pct_table(sol.groupby("Cl_solos")["ha_bacia"].sum().to_dict(), total) if len(sol) else {},
                  "unidades_sbcs": pct_table(sol.groupby("SBCS")["ha_bacia"].sum().to_dict(), total) if len(sol) else {}}
    app = clip_polys(lay("conflito_app"), per)
    D["conflito_app"] = {"area_ha": r2(app["ha_bacia"].sum()) if len(app) else 0,
                         "por_classe": pct_table(app.groupby("NIVEL_II")["ha_bacia"].sum().to_dict(), total) if len(app) else {},
                         "metodo": "uso não natural (IAT 2012-2016) dentro de 30 m dos cursos d'água e 50 m das nascentes"}
    for k, campo, chave in [("ucs_estaduais", "nome", "ucs"), ("ucs_federais", "nome", "ucs_federais"), ("assentamentos", "nome", "assentamentos"),
                            ("terras_indigenas", "nome", "terras_indigenas"), ("quilombolas", "nome", "quilombolas"),
                            ("faxinais_territorios", "nome", "faxinais_territorios")]:
        g = clip_polys(lay(k), per)
        D[chave] = [{"nome": getattr(r, campo, None), "ha": r2(r.ha_bacia)} for r in g.itertuples()] if len(g) else []
    piv = clip_polys(lay("pivos"), per)
    piv = piv[piv.geom_type.isin(["Polygon", "MultiPolygon"])] if len(piv) else piv
    D["pivos"] = {"n": int(len(piv)), "area_ha": r2(piv["ha_bacia"].sum()) if len(piv) else 0}
    # CAR: imóveis ativos da base federal (SICAR), geometria completa; um imóvel pode vir partido nas divisas das áreas
    car = clip_polys(lay("car"), per)
    if len(car):
        cu = car.to_crs(CRS_UTM)
        uni = lambda g: float(g.geometry.union_all().area / 1e4) if len(g) else 0.0  # imóveis se sobrepõem: união, não soma
        im = car.groupby("cod_imovel").agg(municipio=("municipio", "first"), area_ha=("area_ha", "first"), m_fiscal=("m_fiscal", "first"),
                                           clas_mod=("clas_mod", "first"), tipo_imovel=("tipo_imovel", "first"), condicao=("condicao", "first"),
                                           dat_criacao=("dat_criacao", "first"), ha_bacia=("ha_bacia", "sum")).reset_index()
        im = im[im["ha_bacia"] >= 0.01].sort_values("ha_bacia", ascending=False)
        D["car"] = {"n_imoveis": int(len(im)), "area_declarada_ha": r2(im["area_ha"].sum()), "area_dentro_bacia_ha": r2(uni(cu)),
                    "pct_bacia_coberta": r2(min(100.0, 100 * uni(cu) / total)),
                    "por_modulos_fiscais": {k: {"n": int((im.clas_mod == k).sum()), "ha_na_bacia": r2(uni(cu[cu.clas_mod == k]))}
                                            for k in ["0-4", "4-10", "10-20", "20-50", ">50"]},
                    "por_condicao": {str(k): int(v) for k, v in im["condicao"].value_counts().items()},
                    "por_tipo": {str(k): int(v) for k, v in im["tipo_imovel"].value_counts().items()},
                    "imoveis": [{k: (r2(v) if isinstance(v, float) else v) for k, v in r.items()} for r in im.to_dict("records")],
                    "fonte": MAN["car"]["fonte"],
                    "nota": "CAR é autodeclaratório (não é cadastro fundiário). Imóveis ativos no SICAR; área declarada é a do imóvel inteiro, "
                            "'na bacia' é a parte dentro do perímetro. Sobreposições entre imóveis são contadas uma vez na área coberta."}
    hid = lin("hidrografia")
    D["hidrografia"] = {"km": r2(km(hid)), "densidade_drenagem_km_km2": r2(km(hid) / (total / 100)),
                        "por_strahler": {str(int(k)): r2(km(v)) for k, v in hid.groupby("nustrahler")} if len(hid) else {},
                        "nomeados": sorted(set(str(x).strip() for x in hid.get("NomeRio", pd.Series(dtype=object)).dropna() if str(x).strip()))[:40] if len(hid) else [],
                        "dominialidade": hid.groupby("dedominial").apply(km).round(2).to_dict() if len(hid) and "dedominial" in hid else {}}
    nas = lay("nascentes"); nas = nas[nas.within(per_geom)] if len(nas) else nas
    D["nascentes"] = {"n": int(len(nas)), "por_km2": r2(len(nas) / (total / 100)), "metodo": "início dos trechos de 1ª ordem da rede ottocodificada IAT 2020"}
    est = lin("estradas")
    rod = lin("rodovias")
    D["estradas"] = {"km": r2(km(est)), "densidade_km_km2": r2(km(est) / (total / 100)),
                     "por_classe": {k: r2(km(v)) for k, v in est.groupby("grupo")} if len(est) else {},
                     "rodovias_km": r2(km(rod)),
                     "nomeadas": sorted(set(str(x) for x in rod.get("ref", pd.Series(dtype=object)).dropna() if str(x).strip()))[:20] if len(rod) else []}
    fer = lin("ferrovias")
    D["ferrovias_km"] = r2(km(fer))
    dis = lin("distribuicao")
    lt = lin("linhas_transmissao")
    D["energia"] = {"distribuicao_km_por_tensao_kv": {k: r2(km(v)) for k, v in dis.groupby("grupo")} if len(dis) else {},
                    "transmissao_km": r2(km(lt)),
                    "subestacoes_n": int(len(pts("subestacoes"))),
                    "usinas": pts("usinas").drop(columns=["geometry", "areas"], errors="ignore").to_dict("records"),
                    "gd_solar_n": int(len(pts("gd_solar"))),
                    "gd_solar_kw": r2(pts("gd_solar")["pot_kw"].sum()) if len(L["gd_solar"]) else 0}
    arm = pts("armazens"); D["armazens"] = [{"tipo": getattr(r, "tipo", None), "cap_t": getattr(r, "cap_t", None), "nome": getattr(r, "nome", None)} for r in arm.itertuples()] if len(arm) else []
    suas = pts("equipamentos_suas")
    D["equipamentos_suas"] = suas["grupo"].value_counts().to_dict() if len(suas) else {}
    scob = clip_polys(lay("conectividade_sem_cobertura"), per)
    D["conectividade"] = {"torres_n": int(len(pts("conectividade_torres"))), "sem_cobertura_ha": r2(scob["ha_bacia"].sum()) if len(scob) else 0}
    D["faxinais_n"] = int(len(pts("faxinais")))
    # escoamento (relevo.py)
    lay("escoamento__cruzamentos_estrada"); lay("escoamento__depressoes"); lay("escoamento__fluxo")
    D["escoamento"] = {"cruzamentos_estrada_n": int(len(L["escoamento__cruzamentos_estrada"])),
                       "cruzamentos_top": [{"area_montante_ha": r.area_montante_ha, "declividade_pct": r.declividade_pct, "lat": r2(r.geometry.y), "lon": r2(r.geometry.x)}
                                           for r in L["escoamento__cruzamentos_estrada"].sort_values("area_montante_ha", ascending=False).head(15).itertuples()] if len(L["escoamento__cruzamentos_estrada"]) else [],
                       "depressoes_n": int(len(L["escoamento__depressoes"])),
                       "depressoes_ha": r2(L["escoamento__depressoes"]["area_ha"].sum()) if len(L["escoamento__depressoes"]) else 0}
    ck = REPO / "saida" / s / "relevo" / "checagens.json"
    if not ck.exists():
        raise RuntimeError(f"relevo.py não gerou {ck}; rode scripts/relevo.py antes (senão declividade e escoamento sairiam zerados)")
    D["escoamento"]["checagens"] = json.loads(ck.read_text(encoding="utf-8"))
    if D["escoamento"]["checagens"].get("falhas"):
        raise RuntimeError(f"relevo com falhas em {s}: {D['escoamento']['checagens']['falhas']}")
    if not D["declividade"]:
        raise RuntimeError(f"declividade vazia em {s}")
    # relevo: estatística do MDE 30 m dentro do perímetro
    mde = REPO / "saida" / s / "relevo" / "mde_30m.tif"
    if mde.exists():
        import rasterio, rasterio.mask
        with rasterio.open(mde) as r:
            z, _ = rasterio.mask.mask(r, [per.to_crs(CRS_UTM).geometry.iloc[0]], crop=True, nodata=-9999)
        z = z[0][z[0] != -9999]
        D["relevo"] = {"fonte": "MDE ALOS PALSAR 12,5 m reamostrado a 30 m", "min_m": r2(z.min()), "max_m": r2(z.max()), "media_m": r2(z.mean()),
                       "amplitude_m": r2(z.max() - z.min()), "p10": r2(np.percentile(z, 10)), "p90": r2(np.percentile(z, 90)), "n_celulas": int(z.size)}
    # outorgas SIGARH e licenças (GeoPR, consulta por envelope)
    if not sem_api:
        sg = arcgis_query(cache, "sigarh", "outorgas_sigarh", per_geom)
        if len(sg):
            col = lambda *c: next((x for x in c if x in sg.columns), None)
            ct, cd, cu = col("nm_tipo_in", "tipo", "nm_tipo_interferencia"), col("nm_tipo_do", "nm_tipo_documento"), col("desc_finalidades", "nm_finalid", "finalidade", "nm_finalidade")
            # finalidades vêm em lista separada por vírgula ("Criação animal,Sanitário (...)"): conta cada uma
            fin = sg[cu].dropna().astype(str).str.split(",").explode().str.strip() if cu else pd.Series(dtype=str)
            D["outorgas_sigarh"] = {"n": int(len(sg)), "por_tipo": agrupa_pequenas(sg[ct].value_counts().to_dict()) if ct else {},
                                    "por_documento": agrupa_pequenas(sg[cd].value_counts().to_dict()) if cd else {},
                                    "por_uso": agrupa_pequenas(fin[fin != ""].value_counts().to_dict()), "nota_uso": "uma outorga pode ter mais de uma finalidade",
                                    "campos_fonte": list(sg.columns)[:40], **outorgas_detalhe(sg)}
            L["sigarh"] = sg
        geopr_extras(cache, per, per_geom, D, L)


def geopr_extras(cache, per, per_geom, D, L):
    """Licenças ambientais, estações de coleta de água, geologia e geomorfologia (GeoPR/IAT). Só agregados."""
    lc = arcgis_query(cache, "licencas", "licencas_ambientais_sia_sga", per_geom)
    if len(lc):
        vc = lambda c: agrupa_pequenas(lc[c].fillna("Não informado").value_counts().to_dict()) if c in lc.columns else {}  # campo some do serviço: não derruba a bacia
        val = pd.to_datetime(pd.to_numeric(lc["dt_validade"], errors="coerce"), unit="ms", errors="coerce") if "dt_validade" in lc.columns else pd.Series(dtype="datetime64[ns]")
        D["licencas_ambientais"] = {"n": int(len(lc)), "vigentes": int((val >= pd.Timestamp(HOJE)).sum()) if len(val) else None,
                                    "por_modalidade": vc("desc_modalidade"), "por_atividade": vc("desc_grupo_atividade"),
                                    **licencas_detalhe(lc, val >= pd.Timestamp(HOJE) if len(val) else pd.Series(False, index=lc.index)),
                                    "fonte": "IAT, licenças ambientais SIA/SGA (GeoPR)"}
        L["licencas"] = lc
    else:
        D["licencas_ambientais"] = {"n": 0, "fonte": "IAT, licenças ambientais SIA/SGA (GeoPR)"}
    zona = per_geom.buffer(0.02)  # ~2 km: a estação de coleta costuma ficar no exutório ou na captação, na borda
    eq = arcgis_query(cache, "estacoes_agua", "estacoes_coleta_agua_iat", zona)
    D["estacoes_qualidade_agua"] = {"n": int(len(eq)), "n_dentro": int(eq.within(per_geom).sum()) if len(eq) else 0,
                                    "lista": [{"codigo": r.get("codigo"), "corpo_hidrico": r.get("corpo_hidr"), "local": r.get("local_do_p"), "municipio": r.get("municipio"),
                                               "dentro": bool(r.geometry.within(per_geom)), "lat": r2(r.geometry.y), "lon": r2(r.geometry.x)} for _, r in eq.iterrows()],
                                    "fonte": "IAT, estações de coleta de água (GeoPR); perímetro mais 2 km",
                                    "nota": "Localização das estações. Os laudos de qualidade não estão no serviço público; pedir ao IAT/Sanepar."}
    if len(eq): L["estacoes_agua"] = eq
    for chave, serv, campo, fonte in [("geologia", "litologia_pr", "nome_unida", "SGB/MINEROPAR, litologia do Paraná (GeoPR)"),
                                      ("geomorfologia", "zee_unidades_geomorfologicas", "sub_unid_m", "ZEE-PR, unidades geomorfológicas (GeoPR)")]:
        g = clip_polys(arcgis_query(cache, chave, serv, per_geom, dentro=False), per)
        if len(g) and campo in g.columns:
            g[campo] = g[campo].fillna("n.d.")
            if "hierarquia" in g.columns:  # "Formação Rio Paraná", não só "Rio Paraná"
                g[campo] = [f"{h} {n}" if h and h not in ("Não definida", "") else n for h, n in zip(g["hierarquia"], g[campo])]
            D[chave] = {"classes": pct_table(g.groupby(g[campo].fillna("n.d."))["ha_bacia"].sum().to_dict(), D["identificacao"]["area_ha"]), "fonte": fonte}
            L[chave] = g


MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def sigarh_vazao(sg):
    """Maior vazão mensal de captação/lançamento declarada (m³/h, unidade do SIGARH)."""
    cs = [f"vlr_vazao_capt_lanc_{m}" for m in MESES if f"vlr_vazao_capt_lanc_{m}" in sg.columns]
    return sg[cs].apply(pd.to_numeric, errors="coerce").max(axis=1) if cs else pd.Series(float("nan"), index=sg.index)


def licencas_detalhe(lc, vig):
    """Licenças por grupo de atividade e por modalidade, com vigentes e as atividades específicas mais comuns. Sem razão social nem protocolo."""
    s = lc.assign(vig=vig.values, grupo=lc.get("desc_grupo_atividade", pd.Series(index=lc.index, dtype=str)).fillna("Não informado"),
                  mod=lc.get("desc_modalidade", pd.Series(index=lc.index, dtype=str)).fillna("Não informada"))
    grupos, outros = [], []
    for k, g in s.groupby("grupo"):
        (grupos if len(g) >= MIN_AGREG else outros).append({"grupo": k, "n": int(len(g)), "vigentes": int(g["vig"].sum()),
            "atividades": agrupa_pequenas(g["desc_atividade"].dropna().value_counts().head(6).to_dict()) if "desc_atividade" in g and len(g) >= MIN_AGREG else {}})
    grupos = sorted(grupos, key=lambda x: -x["n"])
    if outros: grupos.append({"grupo": "Outros grupos (menos de 3 cada)", "n": sum(x["n"] for x in outros), "vigentes": sum(x["vigentes"] for x in outros), "atividades": {}})
    mods = [{"modalidade": k, "n": int(len(g)), "vigentes": int(g["vig"].sum())} for k, g in s.groupby("mod")]
    peq = [x for x in mods if x["n"] < MIN_AGREG]
    mods = sorted([x for x in mods if x["n"] >= MIN_AGREG], key=lambda x: -x["n"]) + (
        [{"modalidade": "Outras modalidades (menos de 3 cada)", "n": sum(x["n"] for x in peq), "vigentes": sum(x["vigentes"] for x in peq)}] if peq else [])
    return {"por_grupo_detalhe": grupos, "por_modalidade_detalhe": mods,
            "nota_vigencia": "vigente = data de validade igual ou posterior à data do levantamento; dispensas e declarações em geral não têm validade."}


def outorgas_detalhe(sg):
    """Outorgas SIGARH por tipo de interferência e por atividade (finalidade e CNAE), com situação e vazão. Sem requerente nem empreendimento."""
    if "nm_tipo_interferencia" not in sg.columns:
        return {}
    s = sg.assign(vazao=sigarh_vazao(sg), tipo=sg["nm_tipo_interferencia"].fillna("Não informado"),
                  vigente=sg.get("st_portaria", pd.Series(index=sg.index, dtype=str)).eq("DEFERIDA"))
    tipos = []
    for t, g in s.groupby("tipo"):
        fin = g["desc_finalidades"].dropna().astype(str).str.split(",").explode().str.strip() if "desc_finalidades" in g else pd.Series(dtype=str)
        tipos.append({"tipo": t, "n": int(len(g)), "deferidas": int(g["vigente"].sum()), "vazao_total_m3h": r2(g.loc[g["vigente"], "vazao"].sum()),
                      "finalidades": agrupa_pequenas(fin[fin != ""].value_counts().to_dict()) if len(g) >= MIN_AGREG else {}})
    tipos = sorted(tipos, key=lambda x: -x["n"])
    peq = [x for x in tipos if x["n"] < MIN_AGREG]
    tipos = [x for x in tipos if x["n"] >= MIN_AGREG] + ([{"tipo": "Outros tipos (menos de 3 cada)", "n": sum(x["n"] for x in peq), "deferidas": sum(x["deferidas"] for x in peq),
                                                           "vazao_total_m3h": r2(sum(x["vazao_total_m3h"] or 0 for x in peq)), "finalidades": {}}] if peq else [])
    fin = s[s["desc_finalidades"].notna()].assign(f=lambda x: x["desc_finalidades"].astype(str).str.split(",")).explode("f") if "desc_finalidades" in s else s.assign(f="")
    fin["f"] = fin["f"].str.strip()
    fin = fin[fin["f"].notna() & (fin["f"] != "") & (fin["f"] != "None")]
    atv = [{"atividade": k, "n": int(len(g)), "deferidas": int(g["vigente"].sum()), "vazao_total_m3h": r2(g.loc[g["vigente"], "vazao"].sum())} for k, g in fin.groupby("f") if len(g) >= MIN_AGREG]
    return {"por_tipo_detalhe": tipos,
            "por_atividade": sorted(atv, key=lambda x: -x["n"]),
            "por_cnae": agrupa_pequenas(sg["nm_cnae"].dropna().value_counts().head(12).to_dict()) if "nm_cnae" in sg else {},
            # SIGARH é público e o mapa mostra a situação de cada outorga: sem agrupar, para o leitor ver as mesmas situações que a síntese usa
            "por_situacao": {k: int(v) for k, v in sg["st_portaria"].dropna().value_counts().items()} if "st_portaria" in sg else {},
            "irregulares": int(sg["st_portaria"].eq("IRREGULAR").sum()) if "st_portaria" in sg else None,
            "por_corpo_hidrico": agrupa_pequenas(sg["nm_tipo_corpo_hidrico"].dropna().value_counts().to_dict()) if "nm_tipo_corpo_hidrico" in sg else {},
            "vazao_total_m3h": r2(s.loc[s["vigente"] & s["tipo"].str.startswith("Captação"), "vazao"].sum()),
            "nota_vazao": "maior vazão mensal declarada em cada outorga DEFERIDA, em m³/h (unidade do SIGARH). O total geral soma só as captações (superficiais e subterrâneas); lançamentos de efluentes ficam na linha do próprio tipo. Por atividade, uma outorga com várias finalidades entra em cada uma, então as linhas não devem ser somadas."}


def agrupa_pequenas(d):
    """Categorias com menos de MIN_AGREG registros vão para 'Outras' (LGPD)."""
    out, outras = {}, 0
    for k, v in d.items():
        if v < MIN_AGREG: outras += v
        else: out[k] = v
    if outras: out["Outras (categorias com menos de 3)"] = outras  # mesmo < 3: o total n é publicado, então o resto já é dedutível; sem ele a lista não fecha com n
    return out


def coletar_privados(per_geom, D, total):
    """Só agregados (LGPD): contagens, somas de área e distribuições por categoria."""
    df, meta = pontos_packed("caf-pontos.json", per_geom, ["grupo", "ha", "inativa"])
    if df is not None:
        grupos = meta.get("grupos", [])
        D["caf"] = {"n": int(len(df)), "ativas": int((df["inativa"] == 0).sum()), "area_ha": r2(df["ha"].sum()),
                    "por_grupo": agrupa_pequenas({str(grupos[int(k)] if int(k) < len(grupos) else k): int(v) for k, v in df["grupo"].value_counts().items()}),
                    "fonte": meta.get("fonte"), "referencia": meta.get("referencia")}
        if len(df) < MIN_AGREG:  # poucas famílias: área e grupo identificariam a pessoa
            D["caf"] = {"n": None, "faixa": f"<{MIN_AGREG}", "nota": f"menos de {MIN_AGREG} registros: detalhes suprimidos (LGPD)", "fonte": meta.get("fonte")}
    df, meta = pontos_packed("fontes-protegidas.json", per_geom, ["tipo", "ano"])
    if df is not None:
        D["fontes_protegidas"] = {"n": int(len(df)), "por_ano": agrupa_pequenas({str(int(k)): int(v) for k, v in df["ano"].dropna().value_counts().sort_index().items()}),
                                  "fonte": meta.get("fonte"), "referencia": meta.get("referencia")}
    df, meta = pontos_packed("adapar-exploracoes.json.gz", per_geom, ["grupo", "ha", "atividade", "n_propriedades", "n_produtores"])
    if df is not None:
        at = meta.get("atividades", [])
        D["adapar_exploracoes"] = {"n_pontos": int(len(df)), "n_propriedades": int(df["n_propriedades"].sum()), "n_produtores": int(df["n_produtores"].sum()),
                                   "area_ha": r2(df["ha"].sum()), "por_atividade": agrupa_pequenas({str(at[int(k)] if int(k) < len(at) else k): int(v) for k, v in df["atividade"].value_counts().items()}),
                                   "fonte": meta.get("fonte"), "referencia": meta.get("referencia")}
        if len(df) < MIN_AGREG:
            D["adapar_exploracoes"] = {"n_pontos": None, "faixa": f"<{MIN_AGREG}", "nota": f"menos de {MIN_AGREG} registros: detalhes suprimidos (LGPD)"}
    df, meta = pontos_packed("cnpj-agro-pr.json.gz", per_geom, ["cnae", "c"])
    if df is not None:
        cn = meta.get("cnaes", {})
        D["empresas_agro"] = {"n": int(len(df)), "por_cnae": {str(cn.get(k, k)): int(v) for k, v in df["cnae"].value_counts().head(15).items()}, "fonte": meta.get("fonte")}
    df, meta = pontos_packed("cnes-saude-pr.json.gz", per_geom, ["tipo"])
    if df is not None:
        D["saude_cnes"] = {"n": int(len(df)), "por_tipo": df["tipo"].value_counts().head(10).to_dict(), "fonte": meta.get("fonte")}
    for arq, chave in [("unidades-idr-pr.geojson", "unidades_idr"), ("getec-urs-pr.geojson", "urs_getec"), ("urs-graos-pr.geojson", "urs_graos"),
                       ("urs-cafe-pr.geojson", "urs_cafe"), ("urs-pecuaria-corte-pr.geojson", "urs_pecuaria_corte"),
                       ("agroindustrias-idr-pr.geojson", "agroindustrias_idr"), ("estacoes-idr-pr.geojson", "estacoes_idr")]:
        g = geojson_priv(arq, per_geom)
        D[chave] = {"n": int(len(g))}
        for cat in ("tipo", "Projeto", "Tipo de empreendimento"):
            if len(g) and cat in g.columns:
                D[chave]["por_" + slug(cat).replace("-", "_")] = g[cat].value_counts().head(10).to_dict()
    agrotoxicos(per_geom, D)
    D["_lgpd"] = "Bases cadastrais com dado pessoal agregadas por perímetro pelo IDR-Paraná; nenhum dado pessoal é publicado."


def contexto_municipal(cod_ibge, nome_mun, cache, sem_api):
    M = {"cod_ibge": cod_ibge, "nome": nome_mun}
    def J(p):
        try: return json.load(open(p, encoding="utf-8"))
        except Exception as e: print("  [mun] falta", p.name, e); return {}
    mi = J(DGC / "municipios-info.json"); M["municipios_info"] = {"gerado": mi.get("geradoEm"), "fontes": mi.get("fontes"), **mi.get("municipios", {}).get(cod_ibge, {})}
    cl = J(DGC / "clima-historico-pr.json"); M["clima_brdwgd"] = {"fonte": cl.get("fonte"), "citacao": cl.get("citacao"), "doi": cl.get("doi"), "normal_periodo": cl.get("normal"), **cl.get("municipios", {}).get(cod_ibge, {})}
    af = J(DGC / "aspectos-fisicos-pr.json"); M["aspectos_fisicos"] = {"fonte": af.get("fonte"), **af.get("municipios", {}).get(cod_ibge, {})}
    cm = J(DGC / "car-municipios.json"); M["car_municipio"] = {"fonte": cm.get("fonte"), "gerado": cm.get("geradoEm"), "classes": cm.get("classes"), **cm.get("municipios", {}).get(cod_ibge, {})}
    ps = J(DGC / "protecao-social-pr.json"); M["protecao_social"] = {"fonte": ps.get("fonte"), "periodos": ps.get("periodos"), **ps.get("municipios", {}).get(cod_ibge, {})}
    mf = J(DGC / "modulos-fiscais-pr.json"); M["modulo_fiscal"] = {"fonte": mf.get("fonte"), **mf.get("municipios", {}).get(cod_ibge, {})}
    gt = J(DGC / "getec-acomp-municipios.json"); M["idr_getec"] = {"fonte": gt.get("fonte"), "ano": gt.get("ano"), **gt.get("municipios", {}).get(cod_ibge, {})}
    try:
        rows = [r for r in csv.DictReader(open(GH / "censo-parana" / "data" / "populacao_censos.csv", encoding="utf-8")) if r["cod_municipio"] == cod_ibge]
        M["censos"] = {}
        for r in rows: M["censos"].setdefault(r["ano"], {})[r["situacao"]] = int(r["populacao"])
    except Exception as e: print("  [mun] censo-parana", e)
    vbp = {}
    for y in range(2012, 2031):
        p = GH / "vbp-parana" / "dashboard" / "public" / "data" / f"detailed_municipio_{y}.json"
        if not p.exists(): continue
        mun = [x for x in J(p) if str(x.get("cod")) == cod_ibge]
        byc, byp = Counter(), Counter()
        for x in mun: byc[x["c"]] += x["v"]; byp[x["n"]] += x["v"]
        vbp[str(y)] = {"total": r2(sum(byc.values())), "por_cadeia": dict(byc.most_common()), "top_produtos": dict(byp.most_common(8))}
    M["vbp_serie"] = vbp
    try:
        rows = [r for r in csv.DictReader(open(GH / "precos-de-terras" / "data" / "extracted" / "compiled.csv", encoding="utf-8")) if slug(r["territorio"]) == slug(nome_mun)]
        pt = defaultdict(dict)
        for r in rows: pt[r["ano"]][f"{r['categoria']} {r['subcategoria']} {r['classe']}".strip()] = float(r["preco"])
        M["precos_terras"] = dict(sorted(pt.items()))
    except Exception as e: print("  [mun] precos-de-terras", e)
    try:
        df = pd.read_parquet(GH / "emprego-agro-parana" / "data" / "fact" / "caged_agro_pr.parquet", columns=["competencia", "w", "mov", "municipio", "salario"])
        df = df[df["municipio"].astype(str) == cod_ibge[:6]].copy()
        df["ano"] = df["competencia"].astype(str).str[:4]; df["s"] = df["w"] * df["mov"]
        adm = df[df["mov"] > 0]
        M["caged_agro"] = {y: {"admissoes": int((g["w"] * (g["mov"] > 0)).sum()), "desligamentos": int((g["w"] * (g["mov"] < 0)).sum()), "saldo": int(g["s"].sum()),
                               "salario_medio_adm": r2(adm[adm["ano"] == y]["salario"].mean()) if (adm["ano"] == y).any() else None} for y, g in df.groupby("ano")}
    except Exception as e: print("  [mun] caged", e)
    if not sem_api:
        M["ibge"] = {"pop_area_2022": sidra(cache, "pop2022", 4714, "2022", "93,6318", cod_ibge),
                     "pib": sidra(cache, "pib", 5938, "2019,2020,2021,2022", "37,6575,513,517,525,543", cod_ibge),
                     "ppm_2023": sidra(cache, "ppm2023", 3939, "2023", "105", cod_ibge, "79[2670,2675,2672,2681]"),
                     "pam_temp_2023": sidra(cache, "pam_temp", 1612, "2023", "216,214", cod_ibge, "81[2713,2711,2696,2702,2707]"),
                     "pam_perm_2023": sidra(cache, "pam_perm", 1613, "2023", "216,214", cod_ibge, "82[2717,2723,2728,2731,2732]"),
                     "censo_agro_2017": sidra(cache, "censoagro", 6754, "2017", "183,184", cod_ibge)}
    return M


_VBP = {}
SISAGUA = REPO / ".cache" / "sisagua"
PARAM_SISAGUA = ["Escherichia coli", "Coliformes totais", "Turbidez (uT)", "Cloro residual livre (mg/L)", "Fluoreto (mg/L)"]


def sisagua(ID, per_geom, D):
    """Vigiagua/SISAGUA (scripts/sisagua.py): captações públicas no perímetro (+1 km) e agregados dos municípios inteiros."""
    cf, mf = SISAGUA / "captacoes_saa_pr.parquet", SISAGUA / "municipios.json"
    if not (cf.exists() and mf.exists()):
        print("  [sisagua] rode scripts/sisagua.py antes"); return
    cap = gpd.read_parquet(cf)
    zona = gpd.GeoSeries([per_geom], crs=CRS_GEO).to_crs(CRS_UTM).buffer(1000).to_crs(CRS_GEO).iloc[0]
    c = cap[cap.within(zona)].copy()
    c["dentro"] = c.within(per_geom)
    c = c.sort_values(["tipo_captacao", "vazao_captada"], ascending=[False, False])
    campos = ["manancial", "tipo_captacao", "sistema", "operador", "municipio", "outorga", "vazao_captada", "pop_abastecida_sistema", "filtracao", "dentro", "lat", "lon"]
    sup = c[c["tipo_captacao"] == "Superficial"]
    M = json.loads(mf.read_text(encoding="utf-8"))
    muns, tot_ab, vig = [], {}, {}
    for m in ID["municipios"]:
        x = M.get(str(m["cod"])[:6], {})
        ab = x.get("abastecimento", {})
        for tp, v in ab.items():
            t = tot_ab.setdefault(tp, {"n_solucoes": 0, "pop_estimada": 0, "pop_rural": 0})
            for k in t: t[k] += v.get(k, 0)
        linha = {"nome": m["nome"], "abastecimento": ab, "vigilancia": {}}
        for par in PARAM_SISAGUA:
            for tp, v in (x.get("vigilancia", {}).get(par) or {}).items():
                tv = vig.setdefault(par, {}).setdefault(tp, {"n": 0, "fora": 0}); tv["n"] += v["n"]; tv["fora"] += v["fora"]
                linha["vigilancia"].setdefault(par, {})[tp] = v if v["n"] >= MIN_AGREG else {"n": None, "faixa": f"<{MIN_AGREG}"}
        muns.append(linha)
    for par in vig:  # LGPD: poucas amostras de solução individual não aparecem
        for tp, v in vig[par].items():
            v["pct_fora"] = r2(100 * v["fora"] / v["n"]) if v["n"] >= MIN_AGREG else None
            if v["n"] < MIN_AGREG: vig[par][tp] = {"n": None, "faixa": f"<{MIN_AGREG}"}
    ano = next((x.get("ano_vigilancia") for x in M.values() if x.get("ano_vigilancia")), None)
    D["sisagua"] = {"captacoes": [{k: (r2(r[k]) if isinstance(r[k], float) else r[k]) for k in campos} for _, r in c.iterrows()],
                    "n_captacoes_superficiais": int(len(sup)), "n_pocos_saa": int((c["tipo_captacao"] != "Superficial").sum()),
                    "mananciais_captados": sorted(sup["manancial"].dropna().unique().tolist()),
                    "abastecimento_municipios": tot_ab, "vigilancia_municipios": vig, "por_municipio": muns,
                    "ano_vigilancia": ano, "ano_cadastro": next((x.get("ano_cadastro") for x in M.values() if x.get("ano_cadastro")), None),
                    "fonte": "Ministério da Saúde, Vigiagua/SISAGUA (dados abertos); tratamento IDR-Paraná",
                    "nota": ("Captações de sistemas públicos (SAA) no perímetro ou a até 1 km. Abastecimento e vigilância somam os municípios inteiros. "
                             "Fora do padrão (Portaria GM/MS 888/2021): presença de E. coli ou coliformes totais, turbidez acima de 5 uT, "
                             "cloro residual livre abaixo de 0,2 ou acima de 5 mg/L, fluoreto acima de 1,5 mg/L. SAA = sistema público; "
                             "SAC = solução alternativa coletiva; SAI = solução alternativa individual (poço, nascente, cisterna).")}


IH_F = REPO / "fontes" / "infohidro_psh.json"  # coleta única no InfoHidro (SIMEPAR), 2026-12-01; sem atualização automática


def infohidro(ID):
    """Indicadores do InfoHidro para a área de contribuição do manancial (SIA) correspondente à bacia do PSH."""
    if not IH_F.exists():
        return None
    d = json.loads(IH_F.read_text(encoding="utf-8"))
    cod = d["sia_por_bacia"].get(ID["slug"].split("-")[0])
    if not cod:
        return None
    sia = f"SIA-{cod}"
    r2 = lambda x, _r=globals()["r2"]: None if x is None else _r(x)  # campo ausente numa nova coleta não derruba a bacia
    one = lambda k, campo: next((x.get(campo) for x in d["global"].get(k, []) if x.get("sia") == sia), None)
    ag, car, ero = one("/indicadoragrotoxico", "indagrotoxico") or {}, one("/indicadorcarga", "indcarga") or {}, next((x for x in d["global"].get("/erosao", []) if x.get("sia") == sia), {})
    nomes = {c["classid"]: re.sub(r"^[\d.\s]+", "", c["description"]).strip() for c in d["global"].get("landuse_classes", [])}
    evo = d["por_sia"].get(sia, {}).get("evolution") or []
    anos = sorted({e["year"] for e in evo})
    uso = {}
    if anos:
        a0, a1 = anos[0], anos[-1]
        for e in evo:
            if e["year"] in (a0, a1):
                uso.setdefault(nomes.get(e["classid"], e["classid"]), {"ha_ini": 0.0, "ha_fim": 0.0})["ha_ini" if e["year"] == a0 else "ha_fim"] += e.get("hectare") or 0.0
        uso = {k: {"ha_ini": r2(v["ha_ini"]), "ha_fim": r2(v["ha_fim"]), "var_ha": r2(v["ha_fim"] - v["ha_ini"])} for k, v in sorted(uso.items(), key=lambda kv: -kv[1]["ha_fim"])}
    meta = {x.get("descricao"): x.get("params", {}) for x in d["global"].get("/indicador", [])}
    return {"sia": sia, "area_km2": r2(ag.get("AREA_km2")),
            "erosao_pct": {k: ero.get(k) for k in ("erodibilidade", "vulnerabilidade", "susceptibilidade") if ero.get(k)},
            "agrotoxico": {"total_t_ano": r2(ag.get("TOTAL_ton")), "t_km2_ano": r2(ag.get("TOTAL_ton_km2")), "lavoura_temporaria_t": r2(ag.get("AGRIC_ANUAL_ton")),
                           "lavoura_perene_t": r2(ag.get("AGRI_PERENE_ton")), "pastagem_t": r2(ag.get("PASTAGEM_ton")), "silvicultura_t": r2(ag.get("SILVICULTURA_ton"))} if ag else {},
            "cargas_kg_dia": {"N_total": r2(car.get("NT_kg_dia")), "P_total": r2(car.get("PT_kg_dia")), "DBO": r2(car.get("DBO_kg_dia")),
                              "DBO_difusa": r2(one("/estimativas_cargas_dbo", "dboDifusa"))} if car else {},
            "uso_mapbiomas": {"ano_ini": anos[0] if anos else None, "ano_fim": anos[-1] if anos else None, "por_classe": uso},
            "fontes_indicadores": {"erosão": meta.get("ERODIBILIDADE (area em km²)"), "agrotóxico": meta.get("AGROTOXICO (volume comercializado em t/ano)")},
            "coletado_em": d["coletado_em"][:10],
            "fonte": "InfoHidro (SIMEPAR/Sanepar/IAT), infohidro.simepar.br, área de contribuição do manancial (SIA); coleta única em " + d["coletado_em"][:10] + "; tratamento IDR-Paraná",
            "nota": "Valores calculados pelo InfoHidro para a área de contribuição do manancial, que pode diferir do perímetro do PSH. Uso do solo nas classes MapBiomas da série publicada no InfoHidro. O indicador de rebanho bovino do InfoHidro foi omitido por inconsistência nos campos."}



SS_F = REPO / "fontes" / "saude_saneamento_pr.json"  # scripts/saude_saneamento.py (IBGE Censo 2022 e DATASUS/SIH)
ESG = {"rede": "Rede geral, rede pluvial ou fossa ligada à rede", "fossa_septica": "Fossa séptica ou fossa filtro não ligada à rede",
       "fossa_rudimentar": "Fossa rudimentar ou buraco", "vala_rio_outra": ("Vala", "Rio, lago, córrego ou mar", "Outra forma"),
       "sem_banheiro": "Não tinham banheiro nem sanitário"}


EB_F = REPO / "fontes" / "esgoto_bacias.json"  # scripts/esgoto_setores.py (setores do Censo 2022 ponderados por área)


def esgoto_bacia(ID):
    if not EB_F.exists():
        return None
    d = json.loads(EB_F.read_text(encoding="utf-8"))
    b = d["bacias"].get(ID["slug"])
    return {**b, "fonte": d["fonte"], "nota": "Estimativa dentro do perímetro: cada setor censitário entra com a fração da sua área que cai na bacia "
            "(supõe domicílios distribuídos por igual no setor). Setores com sigilo do IBGE em alguma categoria (valor 'X') contam essa categoria como zero."} if b else None


def saude_saneamento(D):
    """Esgotamento (Censo 2022) e internações por doenças de veiculação hídrica (SIH) dos municípios inteiros da área."""
    if not SS_F.exists() or not D.get("municipios_area"):
        return None
    S = json.loads(SS_F.read_text(encoding="utf-8"))
    anos = S["anos_sih"]
    mi = json.load(open(DGC / "municipios-info.json", encoding="utf-8")).get("municipios", {})
    pop = lambda c: ((mi.get(c) or {}).get("pop") or {}).get("valor")
    faixa = lambda n: n if n == 0 or n >= MIN_AGREG else "<3"  # contagem municipal pequena não é publicada (LGPD)
    tot_pr = sum(sum(v.get("intestinais", {}).values()) for v in S["sih_cod6"].values())
    pop_pr = sum(pop(c) or 0 for c in mi)
    linhas = []
    for m in D["municipios_area"]:
        c = m["cod"]; e = S["esgoto_2022"].get(c, {}); h = S["sih_cod6"].get(c[:6], {})
        tot = e.get("Total") or 0
        pc_ = lambda k: r2(100 * (sum(e.get(x, 0) for x in k) if isinstance(k, tuple) else e.get(k, 0)) / tot) if tot else None
        ni, nl = sum(h.get("intestinais", {}).values()), sum(h.get("leptospirose", {}).values())
        p = pop(c) or m.get("pop")
        linhas.append({"cod": c, "nome": m["nome"], "domicilios": tot, **{f"pct_{k}": pc_(v) for k, v in ESG.items()},
                       "intern_intestinais": faixa(ni), "taxa_intestinais_10mil_ano": r2(1e4 * ni / len(anos) / p) if p and (ni == 0 or ni >= MIN_AGREG) else None,
                       "intern_leptospirose": faixa(nl)})
    return {"municipios": linhas, "periodo_sih": f"{anos[0]}-{anos[-1]}",
            "taxa_pr_intestinais_10mil_ano": r2(1e4 * tot_pr / len(anos) / pop_pr) if pop_pr else None,
            "fonte": S["fonte_esgoto"] + "; " + S["fonte_sih"] + "; tratamento IDR-Paraná",
            "nota": "Valores do município inteiro, não só da parte dentro da bacia. Doenças intestinais: CID-10 A00-A09 (cólera, febre tifoide, shiguelose, "
                    "amebíase, diarreia e gastroenterite de origem infecciosa e outras); leptospirose: A27. Internações no SUS por município de residência; "
                    "contagens de 1 ou 2 aparecem como <3. Taxa = média anual por 10 mil habitantes."}


def vbp_produtos(ID):
    """VBP por produto (SEAB/DERAL) do último ano, somando os municípios inteiros que tocam a área; top por município."""
    arqs = sorted((GH / "vbp-parana" / "dashboard" / "public" / "data").glob("detailed_municipio_*.json"))
    if not arqs:
        return {}
    arq = arqs[-1]; ano = arq.stem.rsplit("_", 1)[-1]
    if arq not in _VBP:
        _VBP[arq] = json.loads(arq.read_text(encoding="utf-8"))
    nome = lambda t: re.sub(r"\s+", " ", str(t)).strip().capitalize()
    tot, por_mun = Counter(), {}
    for m in ID["municipios"]:
        c = Counter()
        for x in _VBP[arq]:
            if str(x.get("cod")) == str(m["cod"]): c[nome(x["n"])] += x["v"]
        tot.update(c)
        por_mun[m["nome"]] = [{"produto": k, "valor": r2(v)} for k, v in c.most_common(3)]
    if not tot:
        return {}
    soma = sum(tot.values())
    return {"ano": ano, "total": r2(soma), "n_municipios": len(ID["municipios"]),
            "top_produtos": [{"produto": k, "valor": r2(v), "pct": r2(100 * v / soma)} for k, v in tot.most_common(10)],
            "por_municipio": por_mun, "fonte": "SEAB/DERAL, VBP por produto; soma dos municípios inteiros pelo IDR-Paraná",
            "nota": "Soma dos municípios inteiros que tocam a área, não só da parte dentro do perímetro."}


def resumo_municipios(ID):
    """Tabela curta de todos os municípios da área (população 2022, VBP último ano, peso na área)."""
    mi = json.load(open(DGC / "municipios-info.json", encoding="utf-8")).get("municipios", {})
    out = []
    for m in ID["municipios"]:
        x = mi.get(m["cod"], {})
        out.append({**m, "pct_da_area": r2(100 * m["ha"] / ID["area_ha"]), "pop": (x.get("pop") or {}).get("valor"),
                    "vbp": (x.get("vbp") or {}).get("valB"), "vbp_ano": (x.get("vbp") or {}).get("anoB"),
                    "prefeito": (x.get("prefeito") or {}).get("nome") if isinstance(x.get("prefeito"), dict) else None})
    return out


def clima(ID, cache):
    C = {}
    c = ID["centroide"]
    try:
        import pdfplumber
        nome_pdf = unicodedata.normalize("NFKD", ID["NomeMunicipio"]).encode("ascii", "ignore").decode().replace(" ", "")
        url_pdf = f"https://www.idrparana.pr.gov.br/system/files/publico/agrometeorologia/medias-historicas/{nome_pdf}.pdf"
        f = cache / f"idr_{slug(ID['NomeMunicipio'])}.pdf"
        if not f.exists():
            r = requests.get(url_pdf, timeout=60, headers={"User-Agent": "Mozilla/5.0"})
            if r.status_code == 200 and r.content[:4] == b"%PDF": f.write_bytes(r.content)
        if f.exists():
            with pdfplumber.open(f) as p: txt = "\n".join(pg.extract_text() or "" for pg in p.pages)
            head = re.search(r"ESTACAO:\s*(.+?)\s*/\s*CODIGO:\s*(\d+).*?ALT:\s*(\d+).*?PER\.?:\s*([\d/]+)", txt)
            meses = {}
            for ln in txt.splitlines():
                m = re.match(r"^(JAN|FEV|MAR|ABR|MAI|JUN|JUL|AGO|SET|OUT|NOV|DEZ)\s+(.*)$", ln)
                if m:
                    v = [x.replace(",", ".") for x in m.group(2).split()]
                    try: meses[m.group(1)] = {"tmax": float(v[0]), "tmin": float(v[1]), "tmed": float(v[6]), "ur": float(v[7]), "prec": float(v[10]), "dias_chuva": int(v[13]), "evap": float(v[14]), "insol": float(v[15])}
                    except Exception: pass
            ano = re.search(r"^ANO\s+(.*)$", txt, re.M)
            ext = re.search(r"^EXT\s+([\-\d,]+)\s+(\d{4})\s+([\-\d,]+)\s+(\d{4})", txt, re.M)
            if len(meses) == 12:
                C["idr_normais"] = {"estacao": head.group(1) if head else None, "codigo": head.group(2) if head else None, "altitude_m": int(head.group(3)) if head else None,
                                    "periodo": head.group(4) if head else None, "meses": meses, "linha_ano": ano.group(1).split() if ano else None,
                                    "prec_anual_mm": r2(sum(m["prec"] for m in meses.values())), "tmed_anual": r2(sum(m["tmed"] for m in meses.values()) / 12),
                                    "extremos": ({"tmax_abs": float(ext.group(1).replace(",", ".")), "ano_tmax": ext.group(2), "tmin_abs": float(ext.group(3).replace(",", ".")), "ano_tmin": ext.group(4)} if ext else None),
                                    "fonte_url": url_pdf}
    except Exception as e: print("  [clima] IDR pdf", e)
    era = cached_get(cache, "era5_1991_2020.json", f"https://archive-api.open-meteo.com/v1/archive?latitude={c['lat']:.3f}&longitude={c['lon']:.3f}&start_date=1991-01-01&end_date=2020-12-31&daily=precipitation_sum,temperature_2m_mean&timezone=America%2FSao_Paulo", timeout=180)
    if era and "daily" in era:
        dd = era["daily"]; pm = defaultdict(float); tm = defaultdict(list); yrs = defaultdict(float)
        for t, p, tt in zip(dd["time"], dd["precipitation_sum"], dd["temperature_2m_mean"]):
            pm[t[5:7]] += p or 0; yrs[t[:4]] += p or 0
            if tt is not None: tm[t[5:7]].append(tt)
        n = len(yrs)
        C["era5_1991_2020"] = {"ponto": [c["lat"], c["lon"]], "prec_anual_mm": r2(sum(pm.values()) / n), "tmed": r2(sum(sum(v) / len(v) for v in tm.values()) / 12),
                               "prec_mensal": {k: r2(v / n) for k, v in sorted(pm.items())}, "tmed_mensal": {k: r2(sum(v) / len(v)) for k, v in sorted(tm.items())},
                               "anos": {k: r2(v) for k, v in sorted(yrs.items())}, "ano_mais_seco": min(yrs, key=yrs.get), "ano_mais_chuvoso": max(yrs, key=yrs.get)}
    return C


RECEIT = Path("H:/IDR-PARANA/RECURSOS NATURAIS E SUSTENTABILIDADE/BIDI/xlsx/outputs5/receituarios_classificados.xlsx")
_REC = {}


def agrotoxicos(per_geom, D):
    """Receituários agronômicos (ADAPAR/SIAGRO) agregados por grupo químico e ingrediente. Sem ponto, produtor ou imóvel (LGPD)."""
    if not RECEIT.exists():
        return
    if "df" not in _REC:
        x = pd.read_excel(RECEIT, usecols=["Ingredient", "Quantidade", "Latitude G", "Longitude", "nome_padrao", "grupo", "unidade"])
        x["q"] = pd.to_numeric(x["Quantidade"].astype(str).str.replace(".", "", regex=False).str.replace(",", "."), errors="coerce").fillna(0)
        x["classe"] = x["grupo"].fillna("").str.split().str[0].fillna("Sem_classe").str.capitalize()  # vazio ou NaN -> Sem_classe
        x = x[x["Longitude"].between(-54.7, -48.0) & x["Latitude G"].between(-26.8, -22.4)]  # ponto fora do PR (0,0, lat/lon trocadas) não estica a cobertura
        g = gpd.GeoDataFrame(x, geometry=gpd.points_from_xy(x["Longitude"], x["Latitude G"]), crs=CRS_GEO)
        _REC["df"], _REC["hull"] = g, g.geometry.union_all().convex_hull
    g, hull = _REC["df"], _REC["hull"]
    fonte = "ADAPAR, receituários agronômicos (SIAGRO), extrato fornecido ao IDR-Paraná; agregação IDR-Paraná"
    if not per_geom.within(hull.buffer(0.01)):
        D["agrotoxicos"] = {"cobertura": False, "nota": "Perímetro fora da área coberta pelo extrato de receituários disponível.", "fonte": fonte}
        return
    a = g[g.within(per_geom)]
    if len(a) < MIN_AGREG:
        D["agrotoxicos"] = {"cobertura": True, "n_receituarios": None, "faixa": f"<{MIN_AGREG}", "fonte": fonte}
        return
    cl = a.groupby("classe").agg(n=("q", "size"), kg=("q", lambda v: v[a.loc[v.index, "unidade"] == "kg"].sum()), L=("q", lambda v: v[a.loc[v.index, "unidade"] == "L"].sum()))
    peq = cl[cl["n"] < MIN_AGREG].sum()
    cl = cl[cl["n"] >= MIN_AGREG].sort_values("n", ascending=False).rename(index={"Sem_classe": "Sem classe na fonte"})
    if peq["n"]:  # n_receituarios é publicado: a contagem do resto já é dedutível; as quantidades não
        cl.loc["Outras (classes com menos de 3)"] = peq if peq["n"] >= MIN_AGREG else pd.Series({"n": peq["n"], "kg": float("nan"), "L": float("nan")})
    ing = a.groupby(a["nome_padrao"].fillna(a["Ingredient"]))["q"].size().sort_values(ascending=False)
    D["agrotoxicos"] = {"cobertura": True, "n_receituarios": int(len(a)), "ingredientes_unicos": int(a["nome_padrao"].nunique()),
                        "por_classe": {k: {"n": int(r["n"]), "kg": r2(r["kg"]), "L": r2(r["L"])} for k, r in cl.iterrows()},
                        "top_ingredientes": {k: int(v) for k, v in ing[ing >= MIN_AGREG].head(12).items()},
                        "nota": "Quantidade prescrita nos receituários (kg ou L conforme a formulação; não somar as unidades). O extrato da ADAPAR não informa a data de cada receituário.",
                        "fonte": fonte}


def coletar(area, out, sem_api):
    cache = out / "cache"; cache.mkdir(parents=True, exist_ok=True)
    per = gpd.GeoDataFrame({"slug": [area["slug"]]}, geometry=[area.geometry], crs=CRS_GEO)
    per_geom = area.geometry
    ID = identificacao(area, per)
    total = ID["area_ha"]
    D = {"meta": {"gerado_em": HOJE, "origem_perimetro": "PSH_Areas Prioritarias.zip (IDR-Paraná/IAT, 2026)", "crs_armazenamento": CRS_GEO,
                  "crs_metrico": CRS_UTM, "script": "caracterizar.py"}, "identificacao": ID}
    L = {}
    coletar_camadas(area["slug"], per, per_geom, D, L, total, cache, sem_api)
    coletar_privados(per_geom, D, total)
    D["municipios_area"] = resumo_municipios(ID)
    D["vbp_produtos"] = vbp_produtos(ID)
    D["infohidro"] = infohidro(ID)
    sisagua(ID, per_geom, D)
    D["saude_saneamento"] = saude_saneamento(D)
    D["esgoto_bacia"] = esgoto_bacia(ID)
    D["municipio"] = contexto_municipal(ID["CodIBGE"], ID["NomeMunicipio"], cache, sem_api)
    D["clima"] = clima(ID, cache) if not sem_api else {}
    return D, L, per


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", nargs="*"); ap.add_argument("--todas", action="store_true")
    ap.add_argument("--sem-api", action="store_true"); ap.add_argument("--sem-figuras", action="store_true")
    a = ap.parse_args()
    slugs = list(AREAS.slug) if a.todas else (a.slug or [])
    if not slugs: ap.error("informe --slug ou --todas")
    sys.path.insert(0, str(Path(__file__).resolve().parent)); import figuras as FG
    for s in slugs:
        area = AREAS[AREAS.slug == s]
        if area.empty: sys.exit(f"slug {s} não está em data/areas.geojson")
        area = area.iloc[0]
        out = REPO / "saida" / s; out.mkdir(parents=True, exist_ok=True)
        t = time.time(); print(f"== {s}: {area['nome']} ({area['area_ha']:.0f} ha)")
        if area["tipo"] == "regional":
            print("  regional: pulado aqui (painel regional em regional.py)"); continue
        D, L, per = coletar(area, out, a.sem_api)
        per.to_file(out / "perimetro.geojson", driver="GeoJSON")
        D["figuras"] = {} if a.sem_figuras else FG.figuras(D, L, per, out)
        for f in D["figuras"].values():  # caminho relativo à pasta da área (publicável)
            f["arquivo"] = "figuras/" + Path(f["arquivo"]).name
        D = sem_nan(json.loads(json.dumps(D, default=str)))
        txt = json.dumps(D, ensure_ascii=False, indent=1, allow_nan=False)
        (out / "dados.json").write_text(txt, encoding="utf-8")
        assert "ã" in txt or "ç" in txt or "í" in txt, "UTF-8 perdido"
        soma_uso = sum(v["ha"] for v in D["uso_solo"].values())
        print(f"  OK ({time.time()-t:.0f}s) uso soma {soma_uso:.0f}/{D['identificacao']['area_ha']:.0f} ha; decl {sum(v['ha'] for v in D['declividade'].values()):.0f} ha")


if __name__ == "__main__":
    main()
