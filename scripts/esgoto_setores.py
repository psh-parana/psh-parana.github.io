#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
esgoto_setores.py - esgotamento sanitário por bacia a partir dos setores censitários do Censo 2022 (IBGE).

Entradas (baixadas do FTP do IBGE para .cache/setores/, fora do git):
  - Agregados_por_setores_caracteristicas_domicilio2_BR_*.zip: V00309-V00316 (destino do esgoto dos domicílios
    particulares permanentes ocupados);
  - PR_setores_CD2022.gpkg: malha final de setores do PR, com situação urbana/rural.
Método: ponderação por área. Cada setor contribui com a fração da sua área que cai dentro do perímetro (supõe domicílios
distribuídos por igual no setor; aproximação boa em setor rural grande, ruim só onde o setor é cortado ao meio).
Valores "X" (sigilo do IBGE em setor pequeno) contam como 0 e o número desses setores é informado.
Saídas: fontes/esgoto_bacias.json (lido por caracterizar.py) e camada do mapa 'esgoto_setores' (setores nas bacias).
Uso: py -3.12 scripts/esgoto_setores.py
"""
import json, sys, zipfile
from pathlib import Path
import geopandas as gpd
import pandas as pd
import requests

sys.stdout.reconfigure(encoding="utf-8")
REPO = Path(__file__).resolve().parent.parent
CACHE = REPO / ".cache" / "setores"
OUT = REPO / "fontes" / "esgoto_bacias.json"
FTP = "https://ftp.ibge.gov.br/Censos/Censo_Demografico_2022/Agregados_por_Setores_Censitarios"
ARQ = {"dom2.zip": f"{FTP}/Agregados_por_Setor_csv/Agregados_por_setores_caracteristicas_domicilio2_BR_20250417.zip",
       "PR_setores.gpkg": f"{FTP}/malha_com_atributos/setores/gpkg/UF/PR/PR_setores_CD2022.gpkg"}
VARS = {"V00309": "rede", "V00310": "fossa_septica_ligada_rede", "V00311": "fossa_septica", "V00312": "fossa_rudimentar",
        "V00313": "vala", "V00314": "rio_lago", "V00315": "outra", "V00316": "sem_banheiro"}
CRS_UTM = "EPSG:31982"
FONTE = "IBGE, Censo Demográfico 2022, agregados por setores censitários (características do domicílio, parte 2) e malha de setores; ponderação por área pelo IDR-Paraná"


def baixar():
    CACHE.mkdir(parents=True, exist_ok=True)
    for nome, url in ARQ.items():
        if not (CACHE / nome).exists():
            with requests.get(url, stream=True, timeout=600) as r:
                r.raise_for_status()
                with open(CACHE / f"{nome}.tmp", "wb") as fh:
                    for b in r.iter_content(1 << 20): fh.write(b)
            (CACHE / f"{nome}.tmp").replace(CACHE / nome)


def setores():
    z = zipfile.ZipFile(CACHE / "dom2.zip")
    partes = [ch[ch["setor"].str.startswith("41")] for ch in pd.read_csv(z.open(z.namelist()[0]), sep=";", dtype=str,
                                                                         usecols=["setor", *VARS], chunksize=200_000)]
    a = pd.concat(partes).set_index("setor")
    sigilo = a.eq("X").any(axis=1)
    a = a.apply(pd.to_numeric, errors="coerce").fillna(0).rename(columns=VARS).assign(sigilo=sigilo)
    g = gpd.read_file(CACHE / "PR_setores.gpkg", columns=["CD_SETOR", "SITUACAO", "CD_MUN", "NM_MUN"])
    g = g.join(a, on="CD_SETOR")
    assert g["rede"].notna().mean() > .95, "códigos de setor da malha e dos agregados não batem"
    return g.fillna({k: 0 for k in VARS.values()}).fillna({"sigilo": False})


def main():
    baixar()
    S = setores().to_crs(CRS_UTM)
    S["a_setor"] = S.area
    A = gpd.read_file(REPO / "data" / "areas.geojson")
    A = A[A["tipo"] != "regional"].to_crs(CRS_UTM)
    cats = list(VARS.values())
    out = {}
    for r in A.itertuples():
        x = gpd.clip(S[S.intersects(r.geometry)], r.geometry)
        f = (x.area / x["a_setor"]).clip(0, 1)
        res = {}
        for sit, sub in [("total", x.index), ("urbano", x.index[x["SITUACAO"].eq("Urbana")]), ("rural", x.index[x["SITUACAO"].eq("Rural")])]:
            v = {c: round(float((x.loc[sub, c] * f.loc[sub]).sum()), 1) for c in cats}
            dom = sum(v.values())
            res[sit] = {"domicilios": round(dom), **{f"pct_{c}": round(100 * v[c] / dom, 2) if dom else None for c in cats}}
        res["n_setores"] = int(len(x)); res["setores_com_sigilo"] = int(x["sigilo"].sum())
        out[r.slug] = res
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({"bacias": out, "fonte": FONTE}, ensure_ascii=False), encoding="utf-8")
    print("bacias:", len(out), "->", OUT)
    # camada do mapa: setores que tocam as bacias, com % por destino do esgoto
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import recortar as R
    m = S.to_crs("EPSG:4674")
    dom = m[cats].sum(axis=1)
    lay = m[["CD_SETOR", "SITUACAO", "NM_MUN", "geometry"]].assign(domicilios=dom.round().astype(int),
        pct_rede=(100 * m["rede"] / dom).round(1), pct_fossa_septica=(100 * (m["fossa_septica"] + m["fossa_septica_ligada_rede"]) / dom).round(1),
        pct_fossa_rudimentar=(100 * m["fossa_rudimentar"] / dom).round(1),
        pct_vala_rio_outra=(100 * (m["vala"] + m["rio_lago"] + m["outra"]) / dom).round(1), sigilo=m["sigilo"].map({True: "Sim", False: "Não"}))
    lay = lay[dom > 0]
    lay["faixa_fossa_rudimentar"] = pd.cut(lay["pct_fossa_rudimentar"], [-.1, 25, 50, 75, 100], labels=["até 25%", "25 a 50%", "50 a 75%", "mais de 75%"]).astype(str)
    R.escrever("esgoto_setores", R.rotular(R.recortar(lay, "bacias")), FONTE + ". Valores por setor inteiro.", "bacias")


if __name__ == "__main__":
    main()
