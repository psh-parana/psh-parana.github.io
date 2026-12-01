#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""figuras.py - mapas e gráficos do pré-diagnóstico (adaptado de mapainterativo/scripts/caracterizar_bacia.py)."""
from collections import Counter
from pathlib import Path
import geopandas as gpd

CRS_GEO = "EPSG:4674"
DGC = Path(__file__).resolve().parent.parent.parent / "datageo-command" / "public" / "data"
USO = {"Agricultura Anual": "#f6d55c", "Agricultura Perene": "#ed9c44", "Área Construída": "#b13f3c", "Área Urbanizada": "#e34a33",
       "Corpos d'Água": "#4c78a8", "Corpos d’Água": "#4c78a8", "Floresta Nativa": "#1a7f3b", "Mangue": "#3b9d5d", "Pastagem/Campo": "#a3d47c",
       "Plantios Florestais": "#175c3c", "Solo Exposto/Mineração": "#f0b67f", "Várzea": "#7fc6bc", "Restinga": "#9fd6c8"}
DEC = {"000a003": "#f7fcfd", "003a008": "#ccece6", "008a015": "#66c2a4", "015a025": "#41ae76", "025a045": "#238b45", "045a100": "#006d2c", ">100": "#00441b"}
DECL = {"000a003": "0-3%", "003a008": "3-8%", "008a015": "8-15%", "015a025": "15-25%", "025a045": "25-45%", "045a100": "45-100%", ">100": ">100%"}
SOL = {"LATOSSOLOS": "#f4d6a0", "ARGISSOLOS": "#bc7434", "NEOSSOLOS LITÓLICOS": "#8d5035", "NEOSSOLOS REGOLÍTICOS": "#c1784c", "NEOSSOLOS QUARTZARÊNICOS": "#e8d9a8",
       "GLEISSOLOS": "#2b7da0", "CAMBISSOLOS": "#d89c63", "NITOSSOLOS": "#f8b26a", "ORGANOSSOLOS": "#1f8b4d", "ESPODOSSOLOS": "#6db5a6",
       "AFLORAMENTOS DE ROCHAS": "#593411", "ÁREAS URBANAS": "#9f3a38", "ESPELHOS DAGUA": "#4f9ed9"}
CAR = {"0-4": "#c7e9c0", "4-10": "#74c476", "10-20": "#31a354", "20-50": "#006d2c", ">50": "#00441b"}


def figuras(D, L, per, out):
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch
    import contextily as cx
    figdir = out / "figuras"; figdir.mkdir(exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.titlesize": 11})
    per3857 = per.to_crs(3857); pg = per.geometry.iloc[0]
    ID = D["identificacao"]; nome = ID["Manancial"]; figs = {}

    def clip(k):
        g = L.get(k)
        if g is None or len(g) == 0: return None
        g = gpd.clip(g, per)
        return g[~g.geometry.is_empty].to_crs(3857) if len(g) else None

    def dentro(k):
        g = L.get(k)
        if g is None or len(g) == 0: return None
        g = g[g.within(pg)]
        return g.to_crs(3857) if len(g) else None

    def base(ax, title, sat=True):
        xmin, ymin, xmax, ymax = per3857.total_bounds; pad = (xmax - xmin) * .04
        ax.set_xlim(xmin - pad, xmax + pad); ax.set_ylim(ymin - pad, ymax + pad)
        try:
            cx.add_basemap(ax, crs=per3857.crs, source=cx.providers.Esri.WorldImagery if sat else cx.providers.Esri.WorldGrayCanvas, attribution=False)
        except Exception as e: print("  [fig] basemap", e)
        per3857.boundary.plot(ax=ax, color="#ffffff" if sat else "#000000", linewidth=2)
        ax.set_title(title); ax.set_axis_off()
        ax.text(.99, .01, ("Fundo: Esri World Imagery" if sat else "Fundo: Esri World Gray Canvas") + " · SIRGAS 2000", transform=ax.transAxes, fontsize=6, ha="right",
                color="w" if sat else "k", bbox=dict(facecolor="k" if sat else "w", alpha=.4, pad=1, lw=0))
        ax.set_xlim(xmin - pad, xmax + pad); ax.set_ylim(ymin - pad, ymax + pad)
        moldura(ax)

    def moldura(ax):
        """Elementos de mapa: coordenadas geográficas nas bordas, barra de escala e seta de norte."""
        import math
        import numpy as np
        from pyproj import Transformer
        T = Transformer.from_crs(3857, 4674, always_xy=True)
        x0, x1 = ax.get_xlim(); y0, y1 = ax.get_ylim()
        ax.set_axis_on(); ax.tick_params(labelsize=6, length=2, direction="in")
        xt, yt = np.linspace(x0, x1, 5)[1:-1], np.linspace(y0, y1, 5)[1:-1]
        ax.set_xticks(xt); ax.set_xticklabels([f"{abs(T.transform(x, y0)[0]):.2f}° O".replace(".", ",") for x in xt])
        ax.set_yticks(yt); ax.set_yticklabels([f"{abs(T.transform(x0, y)[1]):.2f}° S".replace(".", ",") for y in yt], rotation=90, va="center")
        k = math.cos(math.radians(T.transform((x0 + x1) / 2, (y0 + y1) / 2)[1]))  # Web Mercator -> metros reais
        alvo = (x1 - x0) * k / 5; e = 10 ** math.floor(math.log10(alvo))
        m = max(v * e for v in (1, 2, 5) if v * e <= alvo)
        bx, by, seg = x0 + (x1 - x0) * .05, y0 + (y1 - y0) * .95, m / k
        ax.plot([bx, bx + seg], [by, by], color="w", lw=5, solid_capstyle="butt", zorder=9)
        ax.plot([bx, bx + seg / 2], [by, by], color="k", lw=3, solid_capstyle="butt", zorder=10)
        ax.plot([bx + seg / 2, bx + seg], [by, by], color="#888", lw=3, solid_capstyle="butt", zorder=10)
        ax.text(bx + seg / 2, by - (y1 - y0) * .025, f"{m/1000:g} km".replace(".", ",") if m >= 1000 else f"{m:g} m", ha="center", va="top", fontsize=7,
                zorder=10, bbox=dict(facecolor="w", alpha=.7, pad=1, lw=0))
        ax.annotate("N", xy=(.96, .97), xytext=(.96, .87), xycoords="axes fraction", ha="center", va="center", fontsize=9, fontweight="bold",
                    arrowprops=dict(facecolor="k", edgecolor="w", width=3, headwidth=9, headlength=8), zorder=10)

    def salvar(fig, name, legenda):
        for ax in fig.axes:  # rótulos "Easting/Northing [metre]" que o geopandas/contextily põem nos mapas
            if "metre" in ax.get_xlabel(): ax.set_xlabel("")
            if "metre" in ax.get_ylabel(): ax.set_ylabel("")
        p = figdir / f"{name}.png"; fig.savefig(p, dpi=150, bbox_inches="tight"); plt.close(fig)
        figs[name] = {"arquivo": str(p), "legenda": legenda}; print("  fig", name)

    def mapa_classes(name, layer, campo, pal, titulo, legenda, labels=None):
        g = clip(layer)
        if g is None: return
        fig, ax = plt.subplots(figsize=(8, 7)); base(ax, titulo, sat=False)
        for k, sub in g.groupby(campo): sub.plot(ax=ax, color=pal.get(k, "#999999"), alpha=.85, linewidth=0)
        h = clip("hidrografia")
        if h is not None: h.plot(ax=ax, color="#1f4fa3", linewidth=.6)
        per3857.boundary.plot(ax=ax, color="k", linewidth=2)
        keys = [k for k in pal if k in set(g[campo])]
        ax.legend(handles=[Patch(color=pal[k], label=(labels or {}).get(k, k)) for k in keys], loc="lower left", fontsize=7, framealpha=.9)
        salvar(fig, name, legenda)

    try:  # 1 localização
        mun = gpd.read_file(DGC / "municipios-pr.geojson").to_crs(CRS_GEO)
        cods = {m["cod"] for m in ID["municipios"]}
        fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 5))
        mun.plot(ax=a1, color="#eeeeee", edgecolor="#bbbbbb", linewidth=.3)
        mun[mun["CD_MUN"].astype(str).isin(cods)].plot(ax=a1, color="#f4a261", edgecolor="#333", linewidth=.5)
        per.plot(ax=a1, color="#d62828", edgecolor="#d62828")
        a1.set_title(f"Localização no Paraná: municípios da área (laranja) e perímetro (vermelho)", fontsize=9); a1.set_axis_off()
        base(a2, f"Perímetro: {nome}")
        h = clip("hidrografia")
        if h is not None: h.plot(ax=a2, color="#4cc9f0", linewidth=.7)
        salvar(fig, "01_localizacao", f"Localização de {nome} no Paraná e perímetro sobre imagem de satélite, com a rede hidrográfica (azul). Perímetro: PSH, áreas prioritárias (IDR-Paraná/IAT, 2026); hidrografia: IAT, rede ottocodificada 2020; fundo: Esri World Imagery.")
    except Exception as e: print("  [fig] localizacao", e)
    mapa_classes("02_uso_solo", "uso_solo", "NIVEL_II", USO, f"Uso e cobertura da terra: {nome}", "Uso e cobertura da terra (IAT/GeoPR, Mapeamento 2012-2016, nível II) recortado pelo perímetro; hidrografia IAT 2020 em azul.")
    mapa_classes("03_declividade", "declividade", "ClDec", DEC, f"Classes de declividade: {nome}", "Classes de declividade calculadas do MDE ALOS PALSAR 12,5 m (reamostrado a 25 m) e recortadas pelo perímetro.", labels=DECL)
    mapa_classes("04_solos", "solos", "Cl_solos", SOL, f"Classes de solos (SiBCS, 1º nível): {nome}", "Classes de solos (IAT/GeoPR, Levantamento de solos do Paraná, EMBRAPA/IAPAR 2008, 1:250.000) recortadas pelo perímetro.")
    alt = clip("altimetria")
    if alt is not None:
        import matplotlib.cm as cm, matplotlib.colors
        ks = sorted(set(alt["ClAlt"]), key=lambda s: int(s.split()[0]))
        pal = {k: matplotlib.colors.to_hex(cm.terrain(.15 + .7 * i / max(1, len(ks) - 1))) for i, k in enumerate(ks)}
        mapa_classes("05_altimetria", "altimetria", "ClAlt", pal, f"Faixas altimétricas: {nome}", "Faixas de 100 m calculadas do MDE ALOS PALSAR 12,5 m (reamostrado a 25 m); hidrografia em azul.")
    try:  # 6 fundiário e territórios
        fig, ax = plt.subplots(figsize=(8, 7)); base(ax, f"Territórios e áreas protegidas: {nome}", sat=False); h = []
        for k, cor, lab in [("assentamentos", "#c98a3a", "Assentamento (INCRA)"), ("ucs_estaduais", "#1e6b46", "UC estadual"), ("ucs_federais", "#0b3d2e", "UC federal"),
                            ("terras_indigenas", "#b0603c", "Terra indígena"), ("faxinais_territorios", "#8e44ad", "Faxinal (território)")]:
            g = clip(k)
            if g is not None: g.plot(ax=ax, facecolor="none", edgecolor=cor, linewidth=1.6, hatch="//"); h.append(Patch(facecolor="none", edgecolor=cor, label=lab))
        from matplotlib.lines import Line2D
        if not h:
            ax.text(.5, .5, "Sem assentamentos, unidades de conservação,\nterras indígenas ou faxinais no perímetro", transform=ax.transAxes, ha="center",
                    va="center", fontsize=9, bbox=dict(facecolor="w", alpha=.85, lw=0))
        h.append(Line2D([], [], color="k", lw=2, label="Perímetro da área prioritária"))
        per3857.boundary.plot(ax=ax, color="k", linewidth=2); ax.legend(handles=h, loc="lower left", fontsize=7, framealpha=.9)
        salvar(fig, "06_car_territorios", "Assentamentos (INCRA), unidades de conservação (IAT/MMA), terras indígenas (FUNAI) e territórios faxinalenses (IAT).")
    except Exception as e: print("  [fig] car", e)
    try:  # 7 pressões
        fig, ax = plt.subplots(figsize=(8, 7)); base(ax, f"Pressões: uso em APP, outorgas e estrada cortando enxurrada: {nome}", sat=False); h = []
        a = clip("conflito_app")
        if a is not None: a.plot(ax=ax, color="#ff006e", alpha=.8); h.append(Patch(color="#ff006e", label="Uso antrópico em APP"))
        hh = clip("hidrografia")
        if hh is not None: hh.plot(ax=ax, color="#1f4fa3", linewidth=.6)
        s = dentro("sigarh")
        if s is not None: s.plot(ax=ax, color="#3a0ca3", marker="^", markersize=22, edgecolor="w", linewidth=.3); h.append(Patch(color="#3a0ca3", label="Outorga/uso de água (SIGARH)"))
        cr = dentro("escoamento__cruzamentos_estrada")
        if cr is not None: cr.plot(ax=ax, color="#f97316", markersize=10, edgecolor="#7c2d12", linewidth=.3); h.append(Patch(color="#f97316", label="Estrada cortando enxurrada (modelo)"))
        per3857.boundary.plot(ax=ax, color="k", linewidth=2); ax.legend(handles=h, loc="lower left", fontsize=7, framealpha=.9)
        salvar(fig, "07_pressoes", "Uso antrópico dentro da APP mínima (30 m dos cursos d'água e 50 m das nascentes; uso IAT 2012-2016 x rede IAT 2020), pontos de outorga/cadastro de uso de água (SIGARH/IAT, GeoPR) e pontos onde caminhos de enxurrada com mais de 5 ha a montante cruzam estradas (modelo D8 sobre MDE ALOS; conferir em campo).")
    except Exception as e: print("  [fig] pressoes", e)
    try:  # 8 outorgas por tipo de interferência (cheio = deferida; vazado = outras situações)
        from matplotlib.lines import Line2D
        s = dentro("sigarh")
        if s is not None and "nm_tipo_interferencia" in s:
            fig, ax = plt.subplots(figsize=(8, 7)); base(ax, f"Outorgas SIGARH por tipo de interferência: {nome}", sat=False); h = []
            hh = clip("hidrografia")
            if hh is not None: hh.plot(ax=ax, color="#9ecae1", linewidth=.6)
            s = s.assign(tipo=s["nm_tipo_interferencia"].fillna("Não informado"))
            dfr = s["st_portaria"].eq("DEFERIDA") if "st_portaria" in s else s["tipo"].notna()
            for i, t in enumerate(s["tipo"].value_counts().index[:8]):
                m = s["tipo"] == t; c = plt.cm.tab10(i)
                if (m & dfr).any(): s[m & dfr].plot(ax=ax, color=c, markersize=26, edgecolor="k", linewidth=.3)
                if (m & ~dfr).any(): s[m & ~dfr].plot(ax=ax, facecolor="none", edgecolor=c, markersize=26, linewidth=1)
                h.append(Line2D([], [], marker="o", ls="", color=c, markeredgecolor="k", label=f"{t} ({int(m.sum())})"))
            h += [Line2D([], [], marker="o", ls="", color="grey", label="cheio: deferida"), Line2D([], [], marker="o", ls="", mfc="none", color="grey", label="vazado: irregular, extinta etc.")]
            per3857.boundary.plot(ax=ax, color="k", linewidth=2); ax.legend(handles=h, loc="lower left", fontsize=6.5, framealpha=.9)
            salvar(fig, "08_outorgas", "Outorgas e cadastros de uso de recursos hídricos por tipo de interferência; símbolo cheio para situação deferida e vazado para as demais (IAT, SIGARH/GeoPR; tratamento IDR-Paraná).")
    except Exception as e: print("  [fig] outorgas", e)
    try:  # 8b licenças ambientais por grupo de atividade (cheio = vigente)
        import pandas as pd
        from matplotlib.lines import Line2D
        s = dentro("licencas")
        if s is not None and "desc_grupo_atividade" in s:
            fig, ax = plt.subplots(figsize=(8, 7)); base(ax, f"Licenças ambientais (IAT) por grupo de atividade: {nome}", sat=False); h = []
            hh = clip("hidrografia")
            if hh is not None: hh.plot(ax=ax, color="#9ecae1", linewidth=.6)
            s = s.assign(grupo=s["desc_grupo_atividade"].fillna("Não informado"))
            vg = pd.to_datetime(pd.to_numeric(s["dt_validade"], errors="coerce"), unit="ms", errors="coerce") >= pd.Timestamp.now() if "dt_validade" in s else s["grupo"].isna()
            for i, t in enumerate(s["grupo"].value_counts().index[:8]):
                m = s["grupo"] == t; c = plt.cm.Set1(i)
                if (m & vg).any(): s[m & vg].plot(ax=ax, color=c, markersize=22, edgecolor="k", linewidth=.3)
                if (m & ~vg).any(): s[m & ~vg].plot(ax=ax, facecolor="none", edgecolor=c, markersize=22, linewidth=1)
                h.append(Line2D([], [], marker="o", ls="", color=c, markeredgecolor="k", label=f"{t} ({int(m.sum())})"))
            h += [Line2D([], [], marker="o", ls="", color="grey", label="cheio: vigente"), Line2D([], [], marker="o", ls="", mfc="none", color="grey", label="vazado: vencida ou sem validade")]
            per3857.boundary.plot(ax=ax, color="k", linewidth=2); ax.legend(handles=h, loc="lower left", fontsize=6.5, framealpha=.9)
            salvar(fig, "08b_licencas", "Licenças ambientais emitidas pelo IAT (SIA/SGA) por grupo de atividade; símbolo cheio para licença vigente e vazado para vencida ou sem data de validade (IAT, GeoPR; tratamento IDR-Paraná).")
    except Exception as e: print("  [fig] licencas", e)
    try:  # 8 infraestrutura
        fig, ax = plt.subplots(figsize=(8, 7)); base(ax, f"Infraestrutura: estradas e rede elétrica: {nome}", sat=False); h = []
        d = clip("distribuicao")
        if d is not None: d.plot(ax=ax, color="#ffb703", linewidth=.5); h.append(Patch(color="#ffb703", label="Rede de distribuição MT (BDGD)"))
        t = clip("linhas_transmissao")
        if t is not None: t.plot(ax=ax, color="#7c3aed", linewidth=1.4); h.append(Patch(color="#7c3aed", label="Linhas de transmissão (EPE)"))
        e = clip("estradas")
        if e is not None:
            e.plot(ax=ax, color="#d00000", linewidth=.5); h.append(Patch(color="#d00000", label="Estradas (OSM)"))
        r = clip("rodovias")
        if r is not None: r.plot(ax=ax, color="#6a040f", linewidth=2); h.append(Patch(color="#6a040f", label="Rodovias federais/estaduais"))
        per3857.boundary.plot(ax=ax, color="k", linewidth=2); ax.legend(handles=h, loc="lower left", fontsize=7, framealpha=.9)
        salvar(fig, "08_infraestrutura", "Malha viária (OpenStreetMap; rodovias DNIT/DER-PR), rede de distribuição de média tensão (ANEEL BDGD COPEL-DIS) e linhas de transmissão (EPE); tratamento IDR-Paraná.")
    except Exception as e: print("  [fig] infra", e)
    try:  # 9 escoamento
        f = L.get("escoamento__fluxo")
        if f is not None and len(f):
            f = f[f["area_contrib_ha"] >= (10 if ID["area_ha"] < 20000 else 50)].to_crs(3857)
            fig, ax = plt.subplots(figsize=(8, 7)); base(ax, f"Caminhos da enxurrada (modelo pelo relevo): {nome}")
            import numpy as np
            f.plot(ax=ax, color="#4cc9f0", linewidth=np.clip(.3 + .6 * np.log10(f["area_contrib_ha"]), .3, 3.5))
            salvar(fig, "09_escoamento", "Caminhos de escoamento superficial calculados pelo relevo (D8, WhiteboxTools) sobre o MDE ALOS PALSAR 12,5 m reamostrado a 30 m; espessura proporcional à área drenada a montante. Modelo, não laudo: não considera bueiros, terraços nem drenagem de estrada.")
    except Exception as e: print("  [fig] escoamento", e)

    def barras(name, d, titulo, legenda, cor="#2a9d8f", labels=None, xlabel="hectares"):
        if not d: return
        ks = list(d); vs = [d[k]["ha"] if isinstance(d[k], dict) else d[k] for k in ks]
        fig, ax = plt.subplots(figsize=(7.5, .42 * len(ks) + 1.4))
        ax.barh([(labels or {}).get(k, k) for k in ks][::-1], vs[::-1], color=cor)
        for i, v in enumerate(vs[::-1]):
            pct = d[ks[::-1][i]].get("pct") if isinstance(d[ks[::-1][i]], dict) else None
            ax.text(v, i, f" {v:,.0f}".replace(",", ".") + (f" ({pct:.1f}%)".replace(".", ",") if pct is not None else ""), va="center", fontsize=8)
        ax.set_title(titulo); ax.set_xlabel(xlabel); ax.spines[["top", "right"]].set_visible(False); ax.set_xlim(0, max(vs) * 1.3 or 1)
        salvar(fig, name, legenda)
    U = (D.get("infohidro") or {}).get("uso_mapbiomas") or {}
    import numpy as np
    if U.get("por_classe"):  # mudança de uso no manancial: barras pareadas (cinza = ano inicial, cor = ano final)
        ks = [k for k, v in U["por_classe"].items() if max(v["ha_ini"], v["ha_fim"]) >= 1][:12]
        fig, ax = plt.subplots(figsize=(7.5, .5 * len(ks) + 1.4)); y = np.arange(len(ks))[::-1]
        ax.barh(y + .2, [U["por_classe"][k]["ha_ini"] for k in ks], .4, color="#bdbdbd", label=str(U["ano_ini"]))
        ax.barh(y - .2, [U["por_classe"][k]["ha_fim"] for k in ks], .4, color="#2a9d8f", label=str(U["ano_fim"]))
        ax.set_yticks(y, ks); ax.set_xlabel("hectares"); ax.legend(fontsize=8, frameon=False); ax.spines[["top", "right"]].set_visible(False)
        ax.set_title(f"Uso da terra no manancial, {U['ano_ini']} e {U['ano_fim']} (MapBiomas)")
        salvar(fig, "g20_mapbiomas_infohidro", f"Área por classe MapBiomas na área de contribuição do manancial em {U['ano_ini']} e {U['ano_fim']}, conforme a série publicada no InfoHidro (SIMEPAR); tratamento IDR-Paraná.")
    barras("g01_uso_solo", D.get("uso_solo"), "Uso e cobertura da terra (ha e %)", "Área por classe de uso e cobertura (IAT/GeoPR, 2012-2016) dentro do perímetro; cálculo em SIRGAS 2000 / UTM 22S.")
    barras("g02_declividade", D.get("declividade"), "Classes de declividade (ha e %)", "Área por classe de declividade (MDE ALOS PALSAR 12,5 m).", cor="#41ae76", labels=DECL)
    barras("g03_solos", D.get("solos", {}).get("unidades_sbcs"), "Unidades de mapeamento de solos (ha e %)", "Área por unidade de mapeamento (IAT/GeoPR, 1:250.000).", cor="#bc7434")
    barras("g04_altimetria", D.get("altimetria"), "Faixas altimétricas (ha e %)", "Área por faixa de 100 m (MDE ALOS PALSAR 12,5 m).", cor="#3b90b7")
    if (D.get("licencas_ambientais") or {}).get("por_grupo_detalhe"):
        barras("g21_licencas", {g["grupo"]: {"ha": g["n"]} for g in D["licencas_ambientais"]["por_grupo_detalhe"]}, "Licenças ambientais por grupo de atividade (nº)",
               "Licenças ambientais do IAT com ponto dentro do perímetro, por grupo de atividade (IAT, SIA/SGA, GeoPR; tratamento IDR-Paraná).", cor="#e76f51", xlabel="licenças")
    if D.get("outorgas_sigarh", {}).get("por_atividade"):
        barras("g19_outorgas", {a["atividade"]: {"ha": a["n"]} for a in D["outorgas_sigarh"]["por_atividade"]}, "Outorgas SIGARH por atividade (nº de registros)",
               "Registros de outorga ou cadastro de uso de água por finalidade declarada; uma outorga pode ter mais de uma (IAT, SIGARH/GeoPR; tratamento IDR-Paraná).", cor="#3a0ca3", xlabel="registros")
    if D.get("conflito_app", {}).get("por_classe"):
        barras("g05_app", D["conflito_app"]["por_classe"], "Uso antrópico dentro da APP (ha)", "Área de uso não natural dentro da APP mínima, por classe de uso (IAT 2012-2016 x rede IAT 2020).", cor="#ff006e")
    if D.get("car", {}).get("por_modulos_fiscais"):
        barras("g06_car", {f"{k} MF": {"ha": v["ha_na_bacia"]} for k, v in D["car"]["por_modulos_fiscais"].items()}, "Área do CAR dentro do perímetro por classe de módulos fiscais (ha)",
               "Área dos imóveis do CAR dentro do perímetro por classe de tamanho em módulos fiscais (SICAR/SFB; tratamento IDR-Paraná).", xlabel="hectares")
    if D.get("adapar_exploracoes", {}).get("por_atividade"):
        barras("g07_exploracoes", {k: {"ha": v} for k, v in D["adapar_exploracoes"]["por_atividade"].items()}, "Explorações pecuárias cadastradas por atividade (nº de pontos)",
               "Número de propriedades com exploração pecuária por atividade principal (ADAPAR, cadastro agropecuário; agregação por perímetro pelo IDR-Paraná, sem dado pessoal).", cor="#8d5035", xlabel="propriedades")
    ma = D.get("municipios_area") or []
    if len(ma) > 1:
        barras("g08_municipios", {m["nome"]: {"ha": m["ha"], "pct": m["pct_da_area"]} for m in ma[:15]}, "Municípios: área dentro do perímetro (ha e % da área)",
               "Área de cada município dentro do perímetro (IBGE, malha 2022; cálculo em UTM 22S).", cor="#e76f51")
    cn = D.get("clima", {}).get("idr_normais", {})
    if cn.get("meses"):
        ms = list(cn["meses"]); fig, ax = plt.subplots(figsize=(8, 4)); ax2 = ax.twinx()
        ax.bar(ms, [cn["meses"][m]["prec"] for m in ms], color="#4c78a8", label="Precipitação (mm)")
        ax2.plot(ms, [cn["meses"][m]["tmax"] for m in ms], "o-", color="#d62828", label="T máx média (°C)"); ax2.plot(ms, [cn["meses"][m]["tmin"] for m in ms], "o-", color="#1d4f91", label="T mín média (°C)")
        ax.set_ylabel("mm"); ax2.set_ylabel("°C"); ax.set_title(f"Climograma: estação {cn['estacao']} ({cn['codigo']}), {cn['periodo']}")
        h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels(); ax.legend(h1 + h2, l1 + l2, loc="upper center", fontsize=8, ncol=3)
        salvar(fig, "g09_climograma", f"Médias mensais de precipitação e temperaturas da estação {cn['estacao']} (IAPAR/IDR-Paraná, código {cn['codigo']}, período {cn['periodo']}).")
    era = D.get("clima", {}).get("era5_1991_2020", {})
    if era.get("anos"):
        fig, ax = plt.subplots(figsize=(8, 3.6)); ys = list(era["anos"]); vs = [era["anos"][y] for y in ys]
        ax.bar(ys, vs, color=["#d62828" if v < era["prec_anual_mm"] * .8 else "#4c78a8" for v in vs]); ax.axhline(era["prec_anual_mm"], color="k", lw=.8, ls="--")
        ax.set_xticks(ys[::3]); ax.set_title("Precipitação anual no centroide, 1991-2020 (ERA5-Land)"); ax.set_ylabel("mm"); ax.spines[["top", "right"]].set_visible(False)
        salvar(fig, "g10_chuva_anual", "Precipitação anual 1991-2020 no centroide do perímetro, reanálise ERA5-Land (ECMWF/Copernicus) via Open-Meteo; tracejado = média; em vermelho, anos abaixo de 80% da média.")
    M = D.get("municipio", {}); mun = ID["NomeMunicipio"]
    cens = M.get("censos", {})
    if cens:
        fig, ax = plt.subplots(figsize=(7, 3.6)); ys = sorted(cens)
        for sit, cor in [("Total", "#333"), ("Urbana", "#2a9d8f"), ("Rural", "#e76f51")]:
            ax.plot(ys, [cens[y].get(sit) for y in ys], "o-", color=cor, label=sit)
        ax.set_title(f"População de {mun} nos Censos (IBGE)"); ax.legend(); ax.spines[["top", "right"]].set_visible(False)
        salvar(fig, "g11_populacao", f"População residente total, urbana e rural de {mun}, município com maior área no perímetro (IBGE, Censos Demográficos).")
    vbp = M.get("vbp_serie", {})
    if vbp:
        ys = sorted(vbp); cad = Counter()
        for y in ys: cad.update(vbp[y]["por_cadeia"])
        top = [c for c, _ in cad.most_common(6)]
        fig, ax = plt.subplots(figsize=(8, 4)); bottom = [0] * len(ys)
        for c, cor in zip(top + ["Outras"], ["#2a9d8f", "#e9c46a", "#f4a261", "#e76f51", "#264653", "#8ab17d", "#bbbbbb"]):
            vals = [(vbp[y]["por_cadeia"].get(c, 0) if c != "Outras" else vbp[y]["total"] - sum(vbp[y]["por_cadeia"].get(t, 0) for t in top)) / 1e6 for y in ys]
            ax.bar(ys, vals, bottom=bottom, color=cor, label=c); bottom = [b + v for b, v in zip(bottom, vals)]
        ax.set_title(f"VBP agropecuário de {mun} por cadeia (R$ milhões correntes)"); ax.legend(fontsize=7, ncol=2); ax.spines[["top", "right"]].set_visible(False); plt.xticks(rotation=45)
        salvar(fig, "g12_vbp", f"Valor Bruto da Produção agropecuária de {mun} por cadeia produtiva, R$ correntes (SEAB/DERAL).")
    vm = {m["nome"]: {"ha": m["vbp"] / 1e6} for m in ma if m.get("vbp")}
    if vm:
        ano = next((m.get("vbp_ano") for m in ma if m.get("vbp_ano")), "")
        barras("g15_vbp_municipios", dict(sorted(vm.items(), key=lambda kv: -kv[1]["ha"])), f"VBP agropecuário dos municípios da área, {ano} (R$ milhões)",
               f"Valor Bruto da Produção agropecuária de cada município que toca o perímetro, {ano}, R$ correntes (SEAB/DERAL). Valor do município inteiro, não só da parte dentro da área.",
               cor="#2a9d8f", xlabel="R$ milhões")
    vp = D.get("vbp_produtos") or {}
    if vp.get("top_produtos"):
        multi = vp.get("n_municipios", 1) > 1
        barras("g13_vbp_produtos", {t["produto"]: {"ha": t["valor"] / 1e6, "pct": t["pct"]} for t in vp["top_produtos"]},
               f"Principais produtos do VBP agropecuário, {vp['ano']} (R$ milhões e %)",
               f"Valor Bruto da Produção agropecuária por produto, {vp['ano']}, R$ correntes (SEAB/DERAL), "
               + ("somando os municípios inteiros que tocam a área." if multi else f"município de {mun}."), cor="#2a9d8f", xlabel="R$ milhões")
    ag = D.get("agrotoxicos", {})
    if ag.get("por_classe"):
        barras("g16_agrotoxicos", {k: {"ha": v["n"]} for k, v in ag["por_classe"].items()}, "Receituários de agrotóxicos por classe de uso (nº)",
               "Número de receituários agronômicos dentro do perímetro por classe de uso do produto (ADAPAR, SIAGRO; agregação IDR-Paraná, sem ponto, produtor ou imóvel).",
               cor="#9d4edd", xlabel="receituários")
    if ag.get("top_ingredientes"):
        barras("g17_ingredientes", {k: {"ha": v} for k, v in ag["top_ingredientes"].items()}, "Ingredientes ativos mais receitados (nº de receituários)",
               "Ingredientes ativos com mais receituários dentro do perímetro (ADAPAR, SIAGRO; agregação IDR-Paraná).", cor="#c77dff", xlabel="receituários")
    for k, cor, tit, fonte in [("geologia", "#8d6e63", "Unidades litológicas (ha e %)", "Litologia do Paraná (SGB/MINEROPAR, GeoPR) recortada pelo perímetro."),
                               ("geomorfologia", "#a1887f", "Subunidades geomorfológicas (ha e %)", "Unidades geomorfológicas do ZEE-PR (GeoPR) recortadas pelo perímetro.")]:
        if D.get(k, {}).get("classes"):
            barras(f"g18_{k}", D[k]["classes"], tit, fonte, cor=cor)
    cg = M.get("caged_agro", {})
    if cg:
        fig, ax = plt.subplots(figsize=(7, 3.4)); ys = sorted(cg)
        ax.bar(ys, [cg[y]["saldo"] for y in ys], color=["#2a9d8f" if cg[y]["saldo"] >= 0 else "#e76f51" for y in ys]); ax.axhline(0, color="k", lw=.6)
        ax.set_title(f"Saldo anual de empregos formais na agropecuária: {mun}"); ax.spines[["top", "right"]].set_visible(False)
        salvar(fig, "g14_caged", "Saldo (admissões menos desligamentos) do emprego formal na agropecuária (CNAE seção A), Novo CAGED/MTE.")
    return figs
