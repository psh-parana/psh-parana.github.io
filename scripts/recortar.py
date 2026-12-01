#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
recortar.py - recorta as camadas do datageo-command (públicas) e as bases estaduais do H: pelos perímetros do PSH.

Saída: data/<camada>.geojson_part-NNN.gz (EPSG:4674) + data/manifest.json (arquivos, nº de feições, fonte).
Toda feição recebe 'areas' = slugs (data/areas.geojson) que ela intercepta, separados por ';'.
Escopo: 'todas' = recorte pela união das 34 áreas; 'bacias' = só as 31 bacias (camadas pesadas).
Dados pessoais (camadas privadas do datageo-command) NÃO passam por aqui: entram só agregados em caracterizar.py.

Uso: py -3.12 scripts/recortar.py [--so camada1,camada2]
"""
import argparse, gzip, json, sys, time
from pathlib import Path
import geopandas as gpd
import pandas as pd
import pyogrio
import shapely
from shapely.geometry import LineString, Point, Polygon

sys.stdout.reconfigure(encoding="utf-8")
REPO = Path(__file__).resolve().parent.parent
GH = REPO.parent
DGC = GH / "datageo-command" / "public" / "data"
H = Path("H:/IDR-PARANA/GEOPROCESSAMENTO")
DATA = REPO / "data"
CRS_GEO, CRS_UTM = "EPSG:4674", "EPSG:31982"
PART_MAX = 25_000_000          # bytes de JSON por parte (antes do gzip)
NATURAIS = {"Floresta Nativa", "Corpos d'Água", "Corpos d’Água", "Várzea", "Mangue", "Restinga"}

AREAS = gpd.read_file(DATA / "areas.geojson").to_crs(CRS_GEO)
BACIAS = AREAS[AREAS.tipo != "regional"]
U = {"todas": AREAS.geometry.union_all(), "bacias": BACIAS.geometry.union_all()}
ERROS = {}
SIMPLIFICA_M = {"uso_solo": 3, "conflito_app": 2, "solos": 10, "ottobacias_idr": 5, "conectividade_sem_cobertura": 10}
MANIFEST_F = DATA / "manifest.json"
MANIFEST = json.loads(MANIFEST_F.read_text(encoding="utf-8")) if MANIFEST_F.exists() else {}


# ---------------------------------------------------------------- escrita
_FACES = None


def faces():
    """Partição do território pelas divisas das 34 áreas: cada face sabe em quais áreas está (aninhamento incluso)."""
    global _FACES
    if _FACES is None:
        b = shapely.union_all([x.boundary for x in AREAS.geometry])
        fs = list(shapely.get_parts(shapely.polygonize(list(shapely.get_parts(b)))))
        F = gpd.GeoDataFrame(geometry=fs, crs=CRS_GEO)
        j = gpd.sjoin(gpd.GeoDataFrame(geometry=F.representative_point(), crs=CRS_GEO), AREAS[["slug", "geometry"]], predicate="within")
        F["areas"] = j.groupby(level=0)["slug"].agg(lambda s: ";".join(sorted(set(s))))
        _FACES = F[F["areas"].notna()].reset_index(drop=True)
    return _FACES


def rotular(g):
    """Parte linhas e polígonos nas divisas das áreas e rotula cada pedaço com as áreas que o contêm (campo 'areas')."""
    g = g.drop(columns=["areas"], errors="ignore").reset_index(drop=True)
    F = faces()
    tipo = g.geom_type.map(lambda t: "pt" if "Point" in t else "ln" if "Line" in t else "pg")
    out = []
    for t, sub in g.groupby(tipo):
        if t == "pt":
            j = gpd.sjoin(sub, F[["areas", "geometry"]], predicate="within", how="inner").drop(columns="index_right")
        else:
            j = gpd.overlay(sub, F[["areas", "geometry"]], how="intersection", keep_geom_type=True)
            j = j[~j.geometry.is_empty]
        out.append(j)
    r = gpd.GeoDataFrame(pd.concat(out, ignore_index=True), geometry="geometry", crs=CRS_GEO) if out else g
    return r[r["areas"].notna()] if "areas" in r else r


def recortar(g, escopo):
    g = (g.set_crs(CRS_GEO) if g.crs is None else g).to_crs(CRS_GEO)
    g = g[g.geometry.notna() & ~g.geometry.is_empty]
    g = g[g.intersects(U[escopo])]
    if g.empty:
        return g
    gt = set(g.geom_type)
    if gt & {"Polygon", "MultiPolygon"}:
        g = g.copy(); g["geometry"] = g.geometry.make_valid()
    if not gt <= {"Point", "MultiPoint"}:
        g = gpd.clip(g, U[escopo])
        g = g[~g.geometry.is_empty]
        if gt & {"Polygon", "MultiPolygon"}:  # o clip pode gerar coleções; fica só a parte de área
            g["geometry"] = g.geometry.map(lambda x: shapely.union_all([p for p in getattr(x, "geoms", [x]) if p.geom_type in ("Polygon", "MultiPolygon")]) if x.geom_type == "GeometryCollection" else x)
            g = g[~g.geometry.is_empty]
    return rotular(g)


def escrever(nome, g, fonte, escopo, extra=None):
    g = g.copy()
    if nome in SIMPLIFICA_M:  # só remove vértices redundantes da fonte (área muda < 0,1%)
        g["geometry"] = g.to_crs(CRS_UTM).geometry.simplify(SIMPLIFICA_M[nome], preserve_topology=True).to_crs(CRS_GEO).values
    for c in g.columns.drop("geometry"):
        if pd.api.types.is_datetime64_any_dtype(g[c]) or g[c].map(lambda v: hasattr(v, "isoformat")).any():
            g[c] = g[c].map(lambda v: v.isoformat() if hasattr(v, "isoformat") else v)
    for c in g.columns.drop("geometry"):  # listas/arrays viram texto 'a; b'
        if g[c].map(lambda v: isinstance(v, (list, tuple)) or hasattr(v, "tolist") and not isinstance(v, str)).any():
            g[c] = g[c].map(lambda v: "; ".join(map(str, list(v))) if hasattr(v, "__iter__") and not isinstance(v, str) else v)
    g["geometry"] = shapely.set_precision(g.geometry.values, 1e-6)
    g = g[~g.geometry.is_empty]
    feats = json.loads(g.to_json(drop_id=True, ensure_ascii=False))["features"]
    partes, atual, tam = [], [], 0
    for ft in feats:
        s = len(json.dumps(ft, ensure_ascii=False))
        if atual and tam + s > PART_MAX:
            partes.append(atual); atual, tam = [], 0
        atual.append(ft); tam += s
    if atual:
        partes.append(atual)
    files = []
    for i, p in enumerate(partes, 1):  # grava em .tmp e só troca quando todas as partes estão prontas
        fn = f"{nome}.geojson_part-{i:03d}.gz"
        with gzip.open(DATA / (fn + ".tmp"), "wt", encoding="utf-8", compresslevel=9) as fh:
            json.dump({"type": "FeatureCollection", "features": p}, fh, ensure_ascii=False)
        files.append(fn)
    for f in DATA.glob(f"{nome}.geojson_part-*.gz"):
        if f.name not in files:
            f.unlink()
    for fn in files:
        (DATA / (fn + ".tmp")).replace(DATA / fn)
    MANIFEST[nome] = {"files": files, "n": len(feats), "fonte": fonte, "escopo": escopo,
                      "bytes_gz": sum((DATA / f).stat().st_size for f in files), **(extra or {})}
    MANIFEST_F.write_text(json.dumps(MANIFEST, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  -> {nome}: {len(feats)} feições, {len(files)} parte(s), {MANIFEST[nome]['bytes_gz']/1e6:.1f} MB gz")


# ---------------------------------------------------------------- fontes datageo-command
def dgc_geojson(arq, drop=()):
    g = gpd.read_file(DGC / arq)
    return g.drop(columns=[c for c in drop if c in g.columns])


def manter(g, campos):
    """Lista de campos permitidos (LGPD): tudo fora dela é descartado."""
    return g[[c for c in campos if c in g.columns] + ["geometry"]]


def dgc_grid(pasta, escopo, poligono=False):
    """Decodifica o grid fatiado (cell 0.25°, deltas encadeados por grupo) só nas células que tocam o escopo."""
    idx = json.loads((DGC / pasta / "index.json").read_text(encoding="utf-8"))
    cd, esc = idx["cell_deg"], idx["escala"]
    grupos = idx.get("classes") or idx.get("tensoes")
    alvo = U[escopo]
    rows = []
    for key in idx["cells"]:
        i, j = map(int, key.split("_"))
        cel = shapely.box(j * cd, i * cd, (j + 1) * cd, (i + 1) * cd)
        if not cel.intersects(alvo):
            continue
        t = json.loads((DGC / pasta / f"{key}.json").read_text(encoding="utf-8"))["t"]
        for k, linhas in enumerate(t):
            px, py = round(j * cd * esc), round(i * cd * esc)
            for ln in linhas:
                pts = []
                for a in range(0, len(ln), 2):
                    px += ln[a]; py += ln[a + 1]
                    pts.append((px / esc, py / esc))
                if poligono:
                    if len(pts) >= 4:
                        rows.append({"grupo": str(grupos[k]), "geometry": Polygon(pts).buffer(0)})
                elif len(pts) >= 2:
                    rows.append({"grupo": str(grupos[k]), "geometry": LineString(pts)})
    g = gpd.GeoDataFrame(rows, crs=CRS_GEO)
    if poligono:  # imóveis que cruzam a borda da célula vêm partidos; não há id para remontar
        g = g[g.area > 0]
    return g, idx.get("fonte", "")


def conectividade_torres():
    a = json.loads((DGC / "conectividade-torres.json").read_text(encoding="utf-8"))
    a = a.get("torres", a) if isinstance(a, dict) else a
    return gpd.GeoDataFrame([{"operadora": r[2], "tecnologias": r[3] if not isinstance(r[3], list) else ",".join(map(str, r[3])),
                              "geometry": Point(r[1], r[0])} for r in a], crs=CRS_GEO)


def gd_solar():
    d = json.load(gzip.open(DGC / "gd-solar-pr.json.gz", "rt", encoding="utf-8"))
    # minimização LGPD: só posição (já arredondada pela fonte) e potência; titular/CPF/CNPJ fora
    return gpd.GeoDataFrame([{"pot_kw": p[2], "geometry": Point(round(p[0], 2), round(p[1], 2))} for p in d["p"]], crs=CRS_GEO), d.get("fonte", "")  # ~1 km: não localiza domicílio


# ---------------------------------------------------------------- fontes H: (por bacia, leitura por bbox)
def por_bacia(arq, layer=None, escopo="bacias", cols=None):
    info = pyogrio.read_info(arq, layer=layer)
    alvo = AREAS if escopo == "todas" else BACIAS
    out = []
    for r in alvo.itertuples():
        bb = tuple(gpd.GeoSeries([r.geometry], crs=CRS_GEO).to_crs(info["crs"]).total_bounds)
        g = pyogrio.read_dataframe(arq, layer=layer, bbox=bb, columns=cols)
        if len(g):
            out.append(g)
    g = pd.concat(out, ignore_index=True)
    return gpd.GeoDataFrame(g, geometry="geometry", crs=info["crs"]).to_crs(CRS_GEO)


CAR_DIR = GH / "datageo-command-dados-locais" / "car-pr"  # um GeoJSON por município, baixado do WFS público do SICAR
CAR_DATA = "baixado em 14/10/2026"
CAR_CLASSES = [("0-4", 4), ("4-10", 10), ("10-20", 20), ("20-50", 50), (">50", float("inf"))]  # módulos fiscais, teto inclusivo


def car_sicar():
    """Imóveis ativos do CAR (base federal) que tocam as bacias, com a geometria e os atributos públicos do SICAR."""
    mun = gpd.read_file(DGC / "municipios-pr.geojson").to_crs(CRS_GEO)
    cods = mun[mun.intersects(U["bacias"])]["CD_MUN"].astype(str)
    arqs = [CAR_DIR / f"{c}.geojson" for c in cods if (CAR_DIR / f"{c}.geojson").exists()]
    if not arqs:
        raise FileNotFoundError(f"acervo do CAR não encontrado em {CAR_DIR} (um GeoJSON por município, do WFS público do SICAR)")
    g = pd.concat([gpd.read_file(a) for a in arqs], ignore_index=True)
    g = gpd.GeoDataFrame(g, geometry="geometry", crs=CRS_GEO)
    g = g[g["status_imovel"] == "AT"]
    g = g[g.intersects(U["bacias"])].drop_duplicates("cod_imovel")
    g["geometry"] = g.geometry.make_valid()
    mf = pd.to_numeric(g["m_fiscal"], errors="coerce")
    g["clas_mod"] = mf.map(lambda v: next((k for k, t in CAR_CLASSES if v <= t), None) if pd.notna(v) else None)
    g["dat_criacao"] = pd.to_datetime(g["dat_criacao"], errors="coerce").dt.strftime("%Y-%m-%d")  # ausente vira null, não "NaT"
    return g.rename(columns={"area": "area_ha"})[["cod_imovel", "municipio", "area_ha", "m_fiscal", "clas_mod", "tipo_imovel", "condicao", "dat_criacao", "geometry"]]


def dedup(g, chave):
    return g.drop_duplicates(subset=chave).reset_index(drop=True)


USO_GPKG = H / "uso do solo_iat_parana/00-Mapeamento_Uso_e_Cobertura_da_Terra_do_Estado_do_Parana_2012_2016/Mapeamento_Uso_e_Cobertura_da_Terra_do_Estado_do_Parana_2012_2016.gpkg"
HIDRO_GPKG = H / "PRHidro/PRHidro2.gpkg"
SOLOS_SHP = H / "Geo/3Solos/Parana/Shapes/SOLOS_SIRGAS2000.shp"


def uso_solo():
    g = dedup(por_bacia(USO_GPKG, cols=["OBJECTID", "NIVEL_I", "NIVEL_II", "NIVEL_III"]), "OBJECTID")
    g["geometry"] = g.geometry.make_valid()
    return g


def hidrografia():
    g = dedup(por_bacia(HIDRO_GPKG, cols=["cotrecho", "noorigem", "nodestino", "noriocomp", "nustrahler", "nuareamont", "dedominial"]), "cotrecho")
    return g.rename(columns={"noriocomp": "NomeRio"})


def nascentes(hid):
    """Nascente = início de trecho de 1ª ordem (Strahler 1), cujo nó de origem não é destino de outro trecho."""
    dest = set(hid["nodestino"])
    h1 = hid[(hid["nustrahler"] == 1) & ~hid["noorigem"].isin(dest)]
    pts = [Point(list(getattr(x, "geoms", [x]))[0].coords[0]) for x in h1.geometry]
    return gpd.GeoDataFrame({"cotrecho": h1["cotrecho"].values}, geometry=pts, crs=CRS_GEO)


def conflito_app(uso, hid, nas):
    """Uso antrópico dentro da APP: 30 m de cada margem dos cursos d'água e raio de 50 m das nascentes (Lei 12.651/2012, mínimos)."""
    app = shapely.union_all(list(hid.to_crs(CRS_UTM).buffer(30).values) + list(nas.to_crs(CRS_UTM).buffer(50).values))
    u = uso[~uso["NIVEL_II"].isin(NATURAIS)].to_crs(CRS_UTM)
    u = u[u.intersects(app)].copy()
    u["geometry"] = u.geometry.intersection(app)
    u = u[~u.geometry.is_empty & u.geom_type.isin(["Polygon", "MultiPolygon"])]
    return u.to_crs(CRS_GEO)[["NIVEL_I", "NIVEL_II", "geometry"]]


# ---------------------------------------------------------------- catálogo
def camadas():
    """(nome, função -> (gdf, fonte), escopo). Ordem = ordem de execução."""
    D = "tratamento IDR-Paraná"
    L = [
        ("municipios", lambda: (dgc_geojson("municipios-pr.geojson"), "IBGE, malha municipal 2022 via " + D), "todas"),
        ("terras_indigenas", lambda: (dgc_geojson("terras-indigenas-pr.geojson"), "FUNAI via " + D), "todas"),
        ("quilombolas", lambda: (dgc_geojson("quilombolas-pr.geojson"), "INCRA via " + D), "todas"),
        ("assentamentos", lambda: (dgc_geojson("assentamentos-incra-pr.geojson"), "INCRA via " + D), "todas"),
        ("faxinais_territorios", lambda: (dgc_geojson("faxinais-territorios-pr.geojson", drop=["recibo_car"]), "IAT via " + D), "todas"),
        ("faxinais", lambda: (dgc_geojson("faxinais-pr.geojson"), "IAT, inventário 2010 via " + D), "todas"),
        ("ucs_federais", lambda: (dgc_geojson("ucs-federais-pr.geojson"), "MMA/CNUC via " + D), "todas"),
        ("ucs_estaduais", lambda: (dgc_geojson("ucs-estaduais-pr.geojson"), "IAT/CNUC via " + D), "todas"),
        ("regionais_idr", lambda: (dgc_geojson("regionais-idr-pr.geojson"), "IDR-Paraná via " + D), "todas"),
        ("associacoes_municipios", lambda: (dgc_geojson("associacoes-pr.geojson"), "Associações de municípios via " + D), "todas"),
        ("pivos", lambda: (manter(dgc_geojson("pivos-pr.geojson"), ["ha", "demanda", "cobertura", "vinculo", "vigente", "situacao", "corpoHidrico", "manancial", "municipio", "fonte"]),
                           "ANA/Embrapa, pivôs centrais via " + D + " (sem titular da outorga)"), "todas"),
        ("equipamentos_suas", lambda: (dgc_geojson("equipamentos-suas-pr.geojson"), "MDS/SUAS via " + D), "todas"),
        ("ferrovias", lambda: (dgc_geojson("ferrovias-pr.geojson"), "OpenStreetMap via " + D), "todas"),
        ("rodovias", lambda: (pd.concat([dgc_geojson("rodovias-federais-pr.geojson").assign(esfera="Federal"),
                                         dgc_geojson("rodovias-estaduais-pr.geojson").assign(esfera="Estadual")], ignore_index=True), "DNIT/DER-PR via " + D), "todas"),
        ("linhas_transmissao", lambda: (dgc_geojson("linhas-transmissao-pr.geojson"), "EPE via " + D), "todas"),
        ("subestacoes", lambda: (dgc_geojson("subestacoes-pr.geojson"), "EPE/ANEEL via " + D), "todas"),
        ("usinas", lambda: (dgc_geojson("usinas-pr.geojson"), "ANEEL/SIGEL via " + D), "todas"),
        ("armazens", lambda: (dgc_geojson("armazens-conab-pr.geojson"), "CONAB, versão pública via " + D), "todas"),
        ("ceasas", lambda: (dgc_geojson("ceasas-pr.geojson"), "CEASA-PR via " + D), "todas"),
        ("rotas_turisticas", lambda: (dgc_geojson("rotas-turisticas-pr.geojson"), "Turismo PR via " + D), "todas"),
        ("adapar_unidades", lambda: (dgc_geojson("adapar-unidades-pr.geojson", drop=["Chefe", "chefe"]), "ADAPAR via " + D), "todas"),
        ("conectividade_sem_cobertura", lambda: (dgc_geojson("conectividade-sem-cobertura.geojson"), "Anatel via " + D), "todas"),
        ("conectividade_torres", lambda: (conectividade_torres(), "Anatel, estações rádio base via " + D), "todas"),
        ("ottobacias_idr", lambda: (dgc_geojson("ottobacias-idr-pr.geojson"), "IDR-Paraná/ANA via " + D), "todas"),
        ("gd_solar", lambda: (lambda g, f: (g, f + "; " + D))(*gd_solar()), "todas"),
        ("estradas", lambda: (lambda g, f: (g, f + "; " + D))(*dgc_grid("estradas", "todas")), "todas"),
        ("distribuicao", lambda: (lambda g, f: (g, f + "; " + D))(*dgc_grid("distribuicao", "todas")), "todas"),
        ("car", lambda: (car_sicar(), "SICAR/Serviço Florestal Brasileiro, Cadastro Ambiental Rural, imóveis ativos (WFS sicar_imoveis_pr, "
                         + CAR_DATA + "); dado público declaratório, sem CPF ou nome; " + D), "bacias"),
        ("solos", lambda: (gpd.read_file(SOLOS_SHP), "IAT/GeoPR, Levantamento de solos do Paraná (EMBRAPA/IAPAR 2008, 1:250.000)"), "todas"),
    ]
    return L


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--so", default="")
    a = ap.parse_args()
    so = set(filter(None, a.so.split(",")))
    for nome, fn, escopo in camadas():
        if so and nome not in so:
            continue
        t = time.time(); print(f"[{nome}] ({escopo})")
        try:
            g, fonte = fn()
            escrever(nome, recortar(gpd.GeoDataFrame(g, geometry="geometry"), escopo), fonte, escopo)
        except Exception as e:  # uma camada com problema não derruba as outras
            ERROS[nome] = f"{type(e).__name__}: {e}"; print("  ERRO", ERROS[nome])
        print(f"     {time.time()-t:.0f}s")
    # bases estaduais do H: por bacia (uso, hidrografia, nascentes, APP)
    if not so or so & {"uso_solo", "hidrografia", "nascentes", "conflito_app"}:
        t = time.time(); print("[uso_solo / hidrografia / nascentes / conflito_app] (bacias)")
        uso = recortar(uso_solo(), "bacias")
        escrever("uso_solo", uso, "IAT/GeoPR, Mapeamento de Uso e Cobertura da Terra do Paraná 2012-2016 (nível II)", "bacias")
        hid = recortar(hidrografia(), "bacias")
        escrever("hidrografia", hid.drop(columns=["noorigem", "nodestino"]), "IAT, rede hidrográfica ottocodificada 2020 (rede_otto_trech_drena_2020_iat)", "bacias")
        nas = recortar(nascentes(hid), "bacias")
        escrever("nascentes", nas, "Derivadas da rede ottocodificada IAT 2020 (início dos trechos de 1ª ordem de Strahler)", "bacias")
        app = recortar(conflito_app(uso, hid, nas), "bacias")
        escrever("conflito_app", app, "Cruzamento uso IAT 2012-2016 x APP mínima (30 m dos cursos d'água, 50 m das nascentes)", "bacias")
        print(f"     {time.time()-t:.0f}s")
    txt = MANIFEST_F.read_text(encoding="utf-8")
    assert "ã" in txt or "ç" in txt, "UTF-8 perdido no manifest"
    if ERROS:
        print("ERROS:", json.dumps(ERROS, ensure_ascii=False, indent=1))
        sys.exit(1)
    print("OK; total gz:", f"{sum(v['bytes_gz'] for v in MANIFEST.values())/1e6:.1f} MB")


if __name__ == "__main__":
    main()
