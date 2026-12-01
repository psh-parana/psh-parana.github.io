#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sisagua.py - Vigiagua/SISAGUA (Ministério da Saúde, dados abertos) para o PSH.

Baixa do bucket público do MS os cadastros de captação, população abastecida e tratamento e a
vigilância (parâmetros básicos), filtra o Paraná e grava:
  - .cache/sisagua/captacoes_saa_pr.parquet: captações de sistemas públicos (SAA), último ano, com
    população abastecida e etapas de tratamento do sistema (lido por caracterizar.py);
  - .cache/sisagua/municipios.json: agregados por município (abastecimento por tipo e amostras de
    vigilância fora do padrão), sem dado pessoal;
  - camada do mapa 'sisagua_captacoes' (data/, manifest), recortada pelas áreas.
LGPD: soluções individuais (SAI) e coletivas (SAC) só entram como contagem/população agregada por
município; endereços de coleta e responsáveis técnicos não são lidos.
Uso: py -3.12 scripts/sisagua.py [--baixar]
"""
import argparse, json, sys, zipfile
from pathlib import Path
import geopandas as gpd
import pandas as pd
import requests

sys.stdout.reconfigure(encoding="utf-8")
REPO = Path(__file__).resolve().parent.parent
CACHE = REPO / ".cache" / "sisagua"
S3 = "https://s3.sa-east-1.amazonaws.com/ckan.saude.gov.br/SISAGUA"
ANO_VIG = 2025  # último ano completo da vigilância
ARQS = {"captacao": "cadastro_pontos_captacao", "populacao": "cadastro_populacao_abastecida",
        "tratamento": "cadastro_tratamento_de_agua", "vigilancia": f"vigilancia_parametros_basicos_{ANO_VIG}"}
COLS = {  # só o necessário (minimização): nada de endereço, telefone, e-mail ou responsável técnico
    "captacao": ["SG_UF", "CO_MUNICIPIO_IBGE", "NO_MUNICIPIO", "SG_INSTITUICAO", "TP_ABASTECIMENTO", "NU_SOLUCAO_ABASTECIMENTO",
                 "NO_SOLUCAO_ABASTECIMENTO", "NO_ETA", "NU_ANO", "TP_CAPTACAO", "NO_CATEGORIA_MANANCIAL", "NO_MANANCIAL",
                 "ST_OUTORGA", "NU_LATITUDE", "NU_LONGITUDE", "NU_VAZAO_CAPTADA"],
    "populacao": ["SG_UF", "CO_MUNICIPIO_IBGE", "TP_ABASTECIMENTO", "NU_SOLUCAO_ABASTECIMENTO", "NU_ANO",
                  "NU_VALOR_POPULACAO_ESTIMADA", "NU_VALOR_RURAL", "NU_VALOR_URBANA", "FILTRACAO", "DESINFECCAO"],
    "tratamento": ["SG_UF", "TP_ABASTECIMENTO", "NU_SOLUCAO_ABASTECIMENTO", "NU_ANO", "TP_FILTRACAO", "ST_POSSUI_DESINFECCAO", "ST_FLUORETACAO"],
    "vigilancia": ["SG_UF", "CO_MUNICIPIO_IBGE", "TP_ABASTECIMENTO", "PARAMETRO", "RESULTADO"],
}
FONTE = "Ministério da Saúde, Vigiagua/SISAGUA (dados abertos); tratamento IDR-Paraná"


def baixar(chave, forcar):
    CACHE.mkdir(parents=True, exist_ok=True)
    pq = CACHE / f"{ARQS[chave]}_PR.parquet"
    if pq.exists() and not forcar:
        return pd.read_parquet(pq)
    z = CACHE / f"{ARQS[chave]}_csv.zip"
    with requests.get(f"{S3}/{ARQS[chave]}_csv.zip", stream=True, timeout=600) as r:
        r.raise_for_status()
        with open(z, "wb") as fh:
            for b in r.iter_content(1 << 20): fh.write(b)
    zf = zipfile.ZipFile(z)
    partes = [ch[ch["SG_UF"] == "PR"] for ch in pd.read_csv(zf.open(zf.namelist()[0]), sep=";", encoding="latin1", dtype=str,
                                                            usecols=COLS[chave], chunksize=500_000)]
    df = pd.concat(partes, ignore_index=True)
    if df.empty: raise RuntimeError(f"SISAGUA {chave}: nenhum registro do PR")
    df.to_parquet(pq); z.unlink()
    print(f"  {chave}: {len(df)} registros do PR")
    return df


num = lambda s: pd.to_numeric(s.astype(str).str.replace(",", ".", regex=False), errors="coerce")
ultimo = lambda df: df[df["NU_ANO"] == df["NU_ANO"].max()]


def captacoes(cap, pop, trat):
    c = ultimo(cap)
    c = c[c["TP_ABASTECIMENTO"] == "SAA"].copy()  # só sistema público: SAI/SAC podem identificar pessoa
    c["lat"], c["lon"] = num(c["NU_LATITUDE"]), num(c["NU_LONGITUDE"])
    c = c[c["lat"].between(-26.8, -22.4) & c["lon"].between(-54.7, -48.0)]
    p = ultimo(pop); p = p[p["TP_ABASTECIMENTO"] == "SAA"]
    p = p.assign(pop=num(p["NU_VALOR_POPULACAO_ESTIMADA"])).groupby("NU_SOLUCAO_ABASTECIMENTO").agg(
        pop_abastecida=("pop", "sum"), filtracao=("FILTRACAO", "first"), desinfeccao=("DESINFECCAO", "first"))
    t = ultimo(trat); t = t[t["TP_ABASTECIMENTO"] == "SAA"].groupby("NU_SOLUCAO_ABASTECIMENTO").agg(
        tipo_filtracao=("TP_FILTRACAO", "first"), fluoretacao=("ST_FLUORETACAO", "first"))
    c = c.join(p, on="NU_SOLUCAO_ABASTECIMENTO").join(t, on="NU_SOLUCAO_ABASTECIMENTO")
    out = pd.DataFrame({
        "manancial": c["NO_MANANCIAL"].str.title(), "categoria": c["NO_CATEGORIA_MANANCIAL"], "tipo_captacao": c["TP_CAPTACAO"].str.capitalize(),
        "sistema": c["NO_SOLUCAO_ABASTECIMENTO"], "codigo_sistema": c["NU_SOLUCAO_ABASTECIMENTO"], "eta": c["NO_ETA"], "operador": c["SG_INSTITUICAO"],
        "municipio": c["NO_MUNICIPIO"].str.title(), "outorga": c["ST_OUTORGA"].map({"S": "Sim", "N": "Não"}),
        "vazao_captada": num(c["NU_VAZAO_CAPTADA"]), "pop_abastecida_sistema": c["pop_abastecida"], "filtracao": c["tipo_filtracao"].fillna(c["filtracao"]),
        "desinfeccao": c["desinfeccao"], "ano": c["NU_ANO"], "lat": c["lat"], "lon": c["lon"]})
    return gpd.GeoDataFrame(out, geometry=gpd.points_from_xy(out["lon"], out["lat"]), crs="EPSG:4674")


def municipios(pop, vig):
    """Agregados por município (código IBGE de 6 dígitos no SISAGUA)."""
    M = {}
    p = ultimo(pop).assign(pop=lambda d: num(d["NU_VALOR_POPULACAO_ESTIMADA"]), rur=lambda d: num(d["NU_VALOR_RURAL"]), urb=lambda d: num(d["NU_VALOR_URBANA"]))
    for (cod, tp), g in p.groupby(["CO_MUNICIPIO_IBGE", "TP_ABASTECIMENTO"]):
        M.setdefault(cod, {"abastecimento": {}, "ano_cadastro": p["NU_ANO"].max()})["abastecimento"][tp] = {
            "n_solucoes": int(g["NU_SOLUCAO_ABASTECIMENTO"].nunique()), "pop_estimada": int(g["pop"].sum()),
            "pop_rural": int(g["rur"].sum()), "pop_urbana": int(g["urb"].sum())}
    v = vig.copy(); r = v["RESULTADO"].astype(str).str.upper(); x = num(v["RESULTADO"].replace({"MENOR_LD": "0"}))
    # Portaria GM/MS 888/2021: presença de E. coli/coliformes; turbidez > 5 uT; cloro residual livre < 0,2 ou > 5 mg/L; fluoreto > 1,5 mg/L
    regras = {"Escherichia coli": r.eq("PRESENTE"), "Coliformes totais": r.eq("PRESENTE"), "Turbidez (uT)": x > 5,
              "Cloro residual livre (mg/L)": (x < 0.2) | (x > 5), "Fluoreto (mg/L)": x > 1.5}
    v["fora"] = False
    for par, cond in regras.items():
        m = v["PARAMETRO"] == par; v.loc[m, "fora"] = cond[m]
    v = v[v["PARAMETRO"].isin(regras)]
    for (cod, par, tp), g in v.groupby(["CO_MUNICIPIO_IBGE", "PARAMETRO", "TP_ABASTECIMENTO"]):
        M.setdefault(cod, {"abastecimento": {}}).setdefault("vigilancia", {}).setdefault(par, {})[tp] = {"n": int(len(g)), "fora": int(g["fora"].sum())}
    for cod in M: M[cod]["ano_vigilancia"] = ANO_VIG
    return M


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--baixar", action="store_true", help="baixa de novo mesmo com cache")
    a = ap.parse_args()
    D = {k: baixar(k, a.baixar) for k in ARQS}
    cap = captacoes(D["captacao"], D["populacao"], D["tratamento"])
    cap.to_parquet(CACHE / "captacoes_saa_pr.parquet")
    print("captações SAA (PR, último ano):", len(cap))
    M = municipios(D["populacao"], D["vigilancia"])
    (CACHE / "municipios.json").write_text(json.dumps(M, ensure_ascii=False), encoding="utf-8")
    print("municípios com dados:", len(M))
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import recortar as R
    g = R.recortar(cap.drop(columns=["lat", "lon"]), "todas")
    R.escrever("sisagua_captacoes", R.rotular(g), FONTE + ". Só captações de sistemas públicos (SAA).", "todas")


if __name__ == "__main__":
    main()
