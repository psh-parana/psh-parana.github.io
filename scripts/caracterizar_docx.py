#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
caracterizar_docx.py - monta o pré-diagnóstico (.docx) de uma área do PSH a partir de saida/<slug>/dados.json,
das figuras e do OSINT scripts/osint/<slug>.json (adaptado de mapainterativo/scripts/caracterizar_bacia_docx.py).

Uso: py -3.12 scripts/caracterizar_docx.py saida/<slug> [saida/<slug2> ...]   (ou --todas)
Regra editorial: toda afirmação carrega (fonte, data); a lista "Referências" no fim detalha cada fonte citada.
"""
import json, re, sys
from pathlib import Path
from docx import Document
from docx.shared import Pt, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT

sys.stdout.reconfigure(encoding="utf-8")
HERE = Path(__file__).resolve().parent
REPO = HERE.parent
DECL = {"000a003": "0-3%", "003a008": "3-8%", "008a015": "8-15%", "015a025": "15-25%", "025a045": "25-45%", "045a100": "45-100%", ">100": ">100%"}
MESES = {"JAN": "janeiro", "FEV": "fevereiro", "MAR": "março", "ABR": "abril", "MAI": "maio", "JUN": "junho", "JUL": "julho", "AGO": "agosto", "SET": "setembro", "OUT": "outubro", "NOV": "novembro", "DEZ": "dezembro"}


def n(x, dec=0):
    if x is None or x == "": return "n.d."
    try: return f"{float(x):,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except (TypeError, ValueError): return str(x)


def pc(x): return f"{(x or 0):.1f}%".replace(".", ",")


def pl(x, sing, plur):
    """Número + palavra no singular ou plural."""
    return f"{n(x)} {sing if x == 1 else plur}"


_IDX = Path(__file__).resolve().parent.parent / "data" / "areas_index.json"
NOMES = {a["slug"]: a["nome"] for a in json.loads(_IDX.read_text(encoding="utf-8"))} if _IDX.exists() else {}
ROTULO_TERR = {"ucs": "UCs estaduais", "ucs_federais": "UCs federais", "assentamentos": "assentamentos", "terras_indigenas": "terras indígenas", "quilombolas": "comunidades quilombolas", "faxinais_territorios": "territórios de faxinais"}


def g(d, *ks, default=None):
    for k in ks:
        d = d.get(k, {}) if isinstance(d, dict) else {}
    return d if d not in ({}, None) else default


def gerar(pasta):
    D = json.load(open(pasta / "dados.json", encoding="utf-8"))
    ID = D["identificacao"]; M = D.get("municipio", {})
    osf = HERE / "osint" / f"{ID['slug']}.json"
    O = json.load(open(osf, encoding="utf-8")) if osf.exists() else {"fatos": {}, "referencias": {}, "narrativa": {}}
    REFS = json.load(open(HERE / "osint" / "_referencias_base.json", encoding="utf-8"))
    REFS.update(O.get("referencias", {})); NARR = O.get("narrativa", {})
    USADAS, AVISOS = [], []

    def C(key):
        if key not in REFS:
            AVISOS.append(f"referência '{key}' ausente"); return ""
        if key not in USADAS: USADAS.append(key)
        return f"({REFS[key]['cit']})"

    doc = Document()
    st = doc.styles["Normal"]; st.font.name = "Arial"; st.font.size = Pt(10.5)
    for s in doc.sections: s.left_margin = s.right_margin = Cm(2.2); s.top_margin = s.bottom_margin = Cm(2)
    H = lambda t, lvl=1: doc.add_heading(t, lvl)

    def P(t, italic=False, size=None):
        if not t or not t.strip(): return
        p = doc.add_paragraph(); r = p.add_run(re.sub(r"\s{2,}", " ", t).strip()); r.italic = italic
        if size: r.font.size = Pt(size)
        p.paragraph_format.space_after = Pt(6)

    def BUL(t):
        if t and t.strip(): doc.add_paragraph(re.sub(r"\s{2,}", " ", t).strip(), style="List Bullet")
    NF, NT = [0], [0]

    def FIG(key, largura=16):
        f = D.get("figuras", {}).get(key)
        p = pasta / "figuras" / f"{key}.png"
        if not f or not p.exists(): return
        NF[0] += 1
        doc.add_picture(str(p), width=Cm(largura)); doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        P(f"Figura {NF[0]}. {f['legenda']}", italic=True, size=9)

    def TAB(titulo, header, rows, fonte):
        if not rows: return
        NT[0] += 1; P(f"Tabela {NT[0]}. {titulo}", italic=True, size=9)
        t = doc.add_table(rows=1, cols=len(header)); t.style = "Light Grid Accent 1"; t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, h in enumerate(header):
            c = t.rows[0].cells[i]; c.text = h; c.paragraphs[0].runs[0].bold = True
        for r in rows:
            cells = t.add_row().cells
            for i, v in enumerate(r): cells[i].text = str(v)
        for row in t.rows:
            for c in row.cells:
                for p in c.paragraphs:
                    for run in p.runs: run.font.size = Pt(9)
        P(f"Fonte: {fonte}", italic=True, size=8.5)

    fato_txt = lambda f: f"{f['texto']} {C(f['ref'])}{' [' + f['data'] + ']' if f.get('data') else ''}"
    def fatos(sec):
        for f in O.get("fatos", {}).get(sec, []): P(fato_txt(f))
    narr = lambda k: NARR.get(k, "")

    nome = ID["Manancial"]; A = ID["area_ha"]; mun = ID["NomeMunicipio"]
    muns = ID["municipios"]; muns_txt = ", ".join(m["nome"] for m in muns)
    tipo = "bacia de manancial de abastecimento público" if ID["tipo"] == "manancial" else "bacia de alta demanda hídrica"
    uso = D.get("uso_solo", {}); dec = D.get("declividade", {}); alt = D.get("altimetria", {}); sol = D.get("solos", {})
    hid = D.get("hidrografia", {}); nas = D.get("nascentes", {}); app = D.get("conflito_app", {}); car = D.get("car", {})
    es = D.get("estradas", {}); en = D.get("energia", {}); ec = D.get("escoamento", {}); rel = D.get("relevo", {})
    cn = g(D, "clima", "idr_normais", default={}); era = g(D, "clima", "era5_1991_2020", default={}); bd = M.get("clima_brdwgd", {}) or {}
    sg = D.get("outorgas_sigarh", {}); kc = ID["kc_gravelius"]
    kc_classe = "alta propensão a enchentes (forma próxima da circular)" if kc <= 1.25 else "propensão média a enchentes" if kc <= 1.5 else "baixa propensão a enchentes (forma alongada)"
    uso_pct = lambda k: pc(uso.get(k, {}).get("pct", 0))
    acima15 = sum(v["ha"] for k, v in dec.items() if k not in ("000a003", "003a008", "008a015"))

    # capa
    t = doc.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run(f"Pré-diagnóstico da {('bacia do ' if not nome.lower().startswith(('rio', 'ribeirão', 'córrego')) else 'bacia do ')}{nome}"); r.bold = True; r.font.size = Pt(20)
    t = doc.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    t.add_run(f"Área prioritária do Programa de Segurança Hídrica do Paraná (PSH): {tipo}\nMunicípios: {muns_txt}").font.size = Pt(12)
    t = doc.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    t.add_run(f"Documento gerado em {D['meta']['gerado_em']} pelo pipeline caracterizar.py (psh-parana.github.io) a partir do perímetro das áreas prioritárias do PSH. "
              "Todas as afirmações trazem a fonte e a data entre parênteses; as referências completas estão no fim. Bases cadastrais entram só agregadas (LGPD).").italic = True
    FIG("01_localizacao", 17)

    H("1. Síntese e indicadores-chave")
    P(f"A {tipo} {nome} tem {n(A)} ha ({n(A/100,1)} km²) e perímetro de {n(ID['perimetro_km'],1)} km; o coeficiente de compacidade de Gravelius é Kc = {n(kc,2)}, "
      f"classe de {kc_classe} {C('villela')} [1975]. Está na grande bacia do {ID.get('grande_bacia') or 'n.d.'}"
      + (f", sub-bacia {ID['sub_bacia']}" if ID.get("sub_bacia") else "") + (f", área do comitê {ID['comite']}" if ID.get("comite") else "")
      + f", e abrange {pl(len(muns), 'município', 'municípios')}: {', '.join(f'{m['nome']} ({n(m['ha'])} ha)' for m in muns)} {C('psh')}."
      + (f" Contém as bacias {', '.join(NOMES.get(s, s) for s in ID['contem'])}." if ID.get("contem") else "") + (f" Está contida em {', '.join(NOMES.get(s, s) for s in ID['contida_em'])}." if ID.get("contida_em") else ""))
    fatos("abastecimento")
    rows = [
        ["Área (perímetro PSH)", f"{n(A)} ha", C("psh")],
        ["Altitude mín. / média / máx.", f"{n(rel.get('min_m'))} / {n(rel.get('media_m'))} / {n(rel.get('max_m'))} m" if rel else "n.d.", C("alos")],
        ["Área com declividade acima de 15%", f"{n(acima15)} ha ({pc(100*acima15/A)})", C("alos")],
        ["Solos (SiBCS 1º nível)", "; ".join(f"{k} {pc(v['pct'])}" for k, v in sol.get("classes", {}).items()) or "n.d.", C("solos")],
        ["Hidrografia / nascentes", f"{n(hid.get('km'),1)} km (Dd {n(hid.get('densidade_drenagem_km_km2'),2)} km/km²); {nas.get('n')} nascentes", C("iat_hidro")],
        ["Precipitação média anual (ERA5-Land 1991-2020)", f"{n(era.get('prec_anual_mm'))} mm", C("era5")],
        ["Floresta nativa / agric. anual / pastagem", " / ".join(uso_pct(k) for k in ["Floresta Nativa", "Agricultura Anual", "Pastagem/Campo"]), C("geopr")],
        ["Uso antrópico em APP mínima", f"{n(app.get('area_ha'),1)} ha", f"{C('geopr')}; {C('lei12651')}"],
        ["Estradas cortando caminhos de enxurrada (>5 ha)", f"{n(ec.get('cruzamentos_estrada_n'))} pontos", C("whitebox")],
        ["Área coberta pelo CAR", pc(car.get("pct_bacia_coberta")), C("sicar")],
        ["Famílias no CAF / explorações pecuárias", f"{g(D,'caf','faixa') or n(g(D,'caf','n'))} / {g(D,'adapar_exploracoes','faixa') or n(g(D,'adapar_exploracoes','n_pontos'))}", f"{C('caf')}; {C('adapar')}"],
        ["Outorgas e cadastros de uso de água (SIGARH)", n(sg.get("n")), C("sigarh")],
    ]
    TAB(f"Indicadores-chave: {nome}", ["Indicador", "Valor", "Fonte"], rows, "elaboração própria a partir das fontes indicadas; cálculos em SIRGAS 2000 / UTM 22S.")
    if NARR.get("riscos"):
        P("Riscos principais apontados pelo levantamento em fontes abertas:")
        for b in NARR["riscos"]: BUL(b)

    H("2. Identificação, localização e método")
    P(f"O centroide está em {str(abs(ID['centroide']['lat'])).replace('.', ',')}° S, {str(abs(ID['centroide']['lon'])).replace('.', ',')}° O; a área mede cerca de "
      f"{n(ID['extensao_ns_km'],1)} km no sentido norte-sul e {n(ID['extensao_eo_km'],1)} km leste-oeste. {narr('drenagem')}")
    P("Método. O perímetro vem das áreas prioritárias do PSH. As bases oficiais (IBGE, INCRA, FUNAI, IAT, MMA, ANEEL, EPE, Anatel, CONAB, SFB/SICAR, OpenStreetMap) (uso da terra IAT 2012-2016, rede hidrográfica ottocodificada IAT 2020, "
      "solos EMBRAPA/IAPAR) foram recortadas pelo perímetro em SIRGAS 2000 (EPSG:4674), e áreas e extensões calculadas em SIRGAS 2000 / UTM 22S (EPSG:31982). Declividade, altimetria, curvas de nível e "
      "o modelo de escoamento (D8) derivam do MDE ALOS PALSAR 12,5 m. Bases cadastrais com dado pessoal (CAF, ADAPAR, IDR, Receita Federal) entram apenas como contagens agregadas. Indicadores municipais "
      f"referem-se a {mun}, município com maior área dentro do perímetro, e estão rotulados como 'município'. Fatos de contexto vêm de pesquisa em fontes abertas (OSINT), com a referência de cada afirmação.")
    if O.get("_nota"): P("Nota do levantamento em fontes abertas: " + O["_nota"], italic=True, size=9)
    TAB("Municípios da área", ["Município", "ha na área", "% da área", "% do município", "População (estimativa IBGE)", "VBP agropecuário (R$ mi)"],
        [[m["nome"], n(m["ha"]), pc(m["pct_da_area"]), pc(m["pct_mun"]), n(m.get("pop")), n((m.get("vbp") or 0) / 1e6, 1) if m.get("vbp") else "n.d."] for m in D.get("municipios_area", [])],
        f"{C('psh')}; {C('ibge_pop')}; {C('vbp')}. Valores do município inteiro.")
    FIG("g15_vbp_municipios", 14)
    FIG("g08_municipios", 13)

    H("3. Abastecimento, usos da água e governança")
    if sg:
        P(f"Usos de água cadastrados. O SIGARH registra {sg['n']} outorgas ou cadastros dentro do perímetro"
          + (": " + "; ".join(f"{n(v)} {k.lower()}" for k, v in sg.get("por_tipo", {}).items()) if sg.get("por_tipo") else "")
          + (f". Por finalidade: {'; '.join(f'{k} {n(v)}' for k, v in sg.get('por_uso', {}).items())}" if sg.get("por_uso") else "") + f" {C('sigarh')}. {narr('outorgas')}")
        if sg.get("por_tipo_detalhe"):
            P(f"Situação dos registros: {'; '.join(f'{k.lower()}: {n(v)}' for k, v in sg.get('por_situacao', {}).items())}. As captações deferidas somam "
              f"{n(sg.get('vazao_total_m3h'), 1)} m³/h ({n((sg.get('vazao_total_m3h') or 0) / 3.6, 1)} L/s), pela maior vazão mensal declarada em cada uma {C('sigarh')}.")
            TAB("Outorgas por tipo de interferência (SIGARH)", ["Tipo", "Registros", "Deferidas", "Vazão deferida (m³/h)", "Finalidades (nº)"],
                [[t["tipo"], n(t["n"]), n(t["deferidas"]), n(t["vazao_total_m3h"], 1), "; ".join(f"{k} {v}" for k, v in (t.get("finalidades") or {}).items())] for t in sg["por_tipo_detalhe"]],
                "IAT, SIGARH (GeoPR); tratamento IDR-Paraná. Uma outorga pode ter mais de uma finalidade.")
            if sg.get("por_atividade"):
                TAB("Outorgas por atividade (finalidade declarada)", ["Atividade", "Registros", "Deferidas", "Vazão deferida (m³/h)"],
                    [[a["atividade"], n(a["n"]), n(a["deferidas"]), n(a["vazao_total_m3h"], 1)] for a in sg["por_atividade"]],
                    "IAT, SIGARH (GeoPR); tratamento IDR-Paraná. Finalidades com menos de 3 registros ficam fora.")
            FIG("08_outorgas", 15); FIG("g19_outorgas", 13)
    lc = D.get("licencas_ambientais") or {}
    if lc.get("n"):
        pa = lc.get("por_atividade") or {}
        P(f"Licenciamento ambiental. O IAT registra {n(lc['n'])} licenças com ponto dentro do perímetro"
          + (f", {n(lc['vigentes'])} vigentes" if lc.get("vigentes") is not None else "")
          + (". Por grupo de atividade: " + "; ".join(f"{k} {n(v)}" for k, v in pa.items()) if pa else "") + f" {C('licencas_iat')}.")
        if lc.get("por_grupo_detalhe"):
            TAB("Licenças ambientais por grupo de atividade (IAT)", ["Grupo", "Licenças", "Vigentes", "Atividades mais comuns (nº)"],
                [[g["grupo"], n(g["n"]), n(g["vigentes"]), "; ".join(f"{k} {v}" for k, v in (g.get("atividades") or {}).items())] for g in lc["por_grupo_detalhe"]],
                f"{C('licencas_iat')}. {lc.get('nota_vigencia', '')}")
            TAB("Licenças ambientais por modalidade (IAT)", ["Modalidade", "Licenças", "Vigentes"],
                [[m["modalidade"], n(m["n"]), n(m["vigentes"])] for m in lc.get("por_modalidade_detalhe", [])], C("licencas_iat"))
            FIG("08b_licencas", 15); FIG("g21_licencas", 13)
    eq = D.get("estacoes_qualidade_agua") or {}
    if eq:
        if eq.get("n"):
            TAB("Estações de coleta de água do IAT no perímetro ou a até 2 km", ["Código", "Corpo hídrico", "Local", "Município", "Posição"],
                [[e["codigo"], e["corpo_hidrico"], e["local"], e["municipio"], "dentro" if e["dentro"] else "até 2 km"] for e in eq["lista"]], C("estacoes_iat"))
        P(("Nenhuma estação de coleta de água do IAT dentro do perímetro ou a até 2 km. " if not eq.get("n") else "")
          + f"Os laudos de qualidade da água não estão no serviço público; devem ser pedidos ao IAT e à Sanepar {C('estacoes_iat')}.")
    S = D.get("sisagua") or {}
    if S:
        TPN = {"SAA": "sistema público (SAA)", "SAC": "solução coletiva (SAC)", "SAI": "solução individual (SAI)"}
        cp = S.get("captacoes") or []
        if cp:
            sup = [c for c in cp if c["tipo_captacao"] == "Superficial"]
            P(f"Captações para abastecimento. O SISAGUA registra {pl(len(sup), 'captação superficial', 'captações superficiais')} e {pl(S.get('n_pocos_saa', 0), 'poço', 'poços')} de sistemas públicos no perímetro ou a até 1 km"
              + (": " + "; ".join(f"{c['manancial'] or 'manancial n.d.'} ({c['sistema']}, {c['operador'] or 'operador n.d.'}, {n(c['vazao_captada'],1)} L/s captados, sistema com {n(c['pop_abastecida_sistema'])} pessoas)" for c in sup[:4]) if sup else "")
              + f" {C('sisagua')}.")
            TAB("Captações de sistemas públicos de abastecimento (SISAGUA)", ["Manancial", "Captação", "Sistema", "Operador", "Vazão (L/s)", "Pop. do sistema", "Outorga", "Posição"],
                [[c["manancial"] or ("poço" if c["tipo_captacao"] != "Superficial" else "n.d."), c["tipo_captacao"], c["sistema"], c["operador"] or "n.d.", n(c["vazao_captada"], 1), n(c["pop_abastecida_sistema"]), c["outorga"] or "n.d.", "dentro" if c["dentro"] else "até 1 km"] for c in cp[:25]],
                C("sisagua"))
        else:
            P(f"O SISAGUA não registra captação de sistema público no perímetro ou a até 1 km {C('sisagua')}.")
        ab = S.get("abastecimento_municipios") or {}
        if ab:
            P(f"Formas de abastecimento nos municípios da área ({S.get('ano_cadastro')}): " + "; ".join(f"{TPN[t]}: {n(v['n_solucoes'])} sistemas/soluções, {n(v['pop_estimada'])} pessoas ({n(v['pop_rural'])} rurais)" for t, v in ab.items() if t in TPN) + f" {C('sisagua')}.")
        vg = S.get("vigilancia_municipios") or {}
        if vg:
            cel = lambda v: "n.d." if not v else ("<3 amostras" if v.get("faixa") else f"{pc(v['pct_fora'])} ({n(v['fora'])}/{n(v['n'])})")
            TAB(f"Qualidade da água para consumo humano: amostras fora do padrão nos municípios da área, Vigiagua {S.get('ano_vigilancia')}", ["Parâmetro", "SAA", "SAC", "SAI"],
                [[p] + [cel(v.get(t)) for t in ("SAA", "SAC", "SAI")] for p, v in vg.items()], f"{C('sisagua')}. {S.get('nota', '')}")
    I = D.get("infohidro") or {}
    if I:
        ag, cg, er, U = I.get("agrotoxico") or {}, I.get("cargas_kg_dia") or {}, I.get("erosao_pct") or {}, I.get("uso_mapbiomas") or {}
        P(f"Manancial no InfoHidro. A bacia corresponde ao manancial {I['sia']} do InfoHidro, com {n(I.get('area_km2'), 1)} km² de área de contribuição. "
          f"Cargas potenciais estimadas: DBO {n(cg.get('DBO'), 1)} kg/dia (difusa {n(cg.get('DBO_difusa'), 1)}), nitrogênio total {n(cg.get('N_total'), 1)} kg/dia e fósforo total {n(cg.get('P_total'), 2)} kg/dia. "
          f"Agrotóxico estimado: {n(ag.get('total_t_ano'), 2)} t/ano, sendo {n(ag.get('lavoura_temporaria_t'), 2)} t em lavoura temporária"
          + (f". Vulnerabilidade à erosão (% da área): {'; '.join(f'{k} {n(v, 1)}' for k, v in er['vulnerabilidade'].items())}" if er.get("vulnerabilidade") else "") + f" {C('infohidro')}.")
        if U.get("por_classe"):
            TAB(f"Uso e cobertura da terra no manancial, {U['ano_ini']} e {U['ano_fim']} (MapBiomas, série do InfoHidro)", ["Classe", f"{U['ano_ini']} (ha)", f"{U['ano_fim']} (ha)", "Variação (ha)"],
                [[k, n(v["ha_ini"], 1), n(v["ha_fim"], 1), n(v["var_ha"], 1)] for k, v in U["por_classe"].items()], f"{C('infohidro')}. {I.get('nota', '')}")
            FIG("g20_mapbiomas_infohidro", 13)
    E = D.get("esgoto_bacia") or {}
    if (E.get("total") or {}).get("domicilios"):
        fs = lambda r: (r.get("pct_fossa_septica") or 0) + (r.get("pct_fossa_septica_ligada_rede") or 0)
        P(f"Esgotamento dentro da bacia. Pelos setores censitários do Censo 2022, estimam-se {n(E['total']['domicilios'])} domicílios dentro do perímetro, "
          f"{n(E['rural']['domicilios'])} rurais. Nos rurais, {n(E['rural'].get('pct_fossa_rudimentar'), 1)}% usam fossa rudimentar e {n(fs(E['rural']), 1)}% fossa séptica; "
          f"nos urbanos, {n(E['urbano'].get('pct_rede'), 1)}% estão ligados à rede geral {C('ibge_setores')}.")
        TAB("Esgotamento sanitário dentro da bacia, Censo 2022 (estimativa por setor censitário)", ["Domicílios", "Estimados", "Rede geral (%)", "Fossa séptica (%)", "Fossa rudimentar (%)", "Vala, rio ou outra (%)", "Sem banheiro (%)"],
            [[k, n(r["domicilios"]), n(r.get("pct_rede"), 1), n(fs(r), 1), n(r.get("pct_fossa_rudimentar"), 1), n((r.get("pct_vala") or 0) + (r.get("pct_rio_lago") or 0) + (r.get("pct_outra") or 0), 1), n(r.get("pct_sem_banheiro"), 1)]
             for k, r in [("Rurais", E["rural"]), ("Urbanos", E["urbano"]), ("Todos", E["total"])]],
            f"{C('ibge_setores')}. {E.get('nota', '')}")
    Q = D.get("saude_saneamento") or {}
    if Q.get("municipios"):
        v = lambda x: x if isinstance(x, str) else n(x)
        piores = sorted([m for m in Q["municipios"] if m.get("pct_fossa_rudimentar") is not None], key=lambda m: -m["pct_fossa_rudimentar"])[:3]
        P(f"Esgotamento sanitário e saúde. No Censo 2022, a fossa rudimentar é a solução de " + "; ".join(f"{n(m['pct_fossa_rudimentar'], 1)}% dos domicílios de {m['nome']}" for m in piores)
          + f" {C('ibge_esgoto')}. As internações por doenças infecciosas intestinais no SUS ({Q['periodo_sih']}) aparecem por município na tabela; a média do Paraná no período é de "
          f"{n(Q.get('taxa_pr_intestinais_10mil_ano'), 1)} por 10 mil habitantes ao ano {C('datasus_sih')}.")
        TAB("Esgotamento sanitário (2022) e internações por doenças de veiculação hídrica nos municípios da área", ["Município", "Rede geral (%)", "Fossa séptica (%)", "Fossa rudimentar (%)", "Sem banheiro (%)", f"Intern. intestinais {Q['periodo_sih']}", "Taxa /10 mil/ano", "Intern. leptospirose"],
            [[m["nome"], n(m["pct_rede"], 1), n(m["pct_fossa_septica"], 1), n(m["pct_fossa_rudimentar"], 1), n(m["pct_sem_banheiro"], 1), v(m["intern_intestinais"]), n(m["taxa_intestinais_10mil_ano"], 1), v(m["intern_leptospirose"])] for m in Q["municipios"]],
            f"{C('ibge_esgoto')}; {C('datasus_sih')}. {Q.get('nota', '')}")
    fatos("governanca"); P(narr("governanca")); fatos("programas")

    H("4. Meio físico")
    H("4.1 Relevo", 2)
    if rel:
        P(f"O MDE ALOS PALSAR (12,5 m, reamostrado a 30 m) indica altitudes entre {n(rel['min_m'])} e {n(rel['max_m'])} m (média {n(rel['media_m'])} m; percentis 10 e 90 de {n(rel['p10'])} e {n(rel['p90'])} m), "
          f"amplitude altimétrica de {n(rel['amplitude_m'])} m {C('alos')}.")
    if alt: P("Faixas altimétricas: " + "; ".join(f"{k}: {pc(v['pct'])}" for k, v in alt.items()) + f" {C('alos')}.")
    FIG("05_altimetria", 14)
    if dec:
        P(f"Declividade. {pc(dec.get('000a003',{}).get('pct',0))} da área tem declividade de 0 a 3%, {pc(dec.get('003a008',{}).get('pct',0))} de 3 a 8% e {pc(dec.get('008a015',{}).get('pct',0))} de 8 a 15%; "
          f"{n(acima15,1)} ha superam 15% {C('alos')}. {narr('declividade')}")
    FIG("03_declividade", 14); FIG("g02_declividade", 13)
    fatos("meio_fisico")
    H("4.2 Solos", 2)
    if sol.get("unidades_sbcs"):
        P(f"O levantamento de solos do Paraná (1:250.000) mapeia as unidades {', '.join(f'{k} ({pc(v['pct'])})' for k, v in sol['unidades_sbcs'].items())}, ou seja, "
          f"{', '.join(f'{k} {pc(v['pct'])}' for k, v in sol['classes'].items())} {C('solos')}. {narr('solos')}")
    FIG("04_solos", 14); FIG("g03_solos", 13)
    for k, tit, ref in [("geologia", "Geologia (unidades litológicas)", "litologia"), ("geomorfologia", "Geomorfologia (subunidades)", "geomorf_zee")]:
        cl = (D.get(k) or {}).get("classes")
        if cl:
            TAB(f"{tit}: {nome}", ["Unidade", "ha", "%"], [[u, n(v["ha"]), pc(v["pct"])] for u, v in cl.items()], C(ref))
            FIG(f"g18_{k}", 13)
    H("4.3 Hidrografia", 2)
    P(f"A rede ottocodificada do IAT soma {n(hid.get('km'),1)} km de cursos d'água (densidade de drenagem de {n(hid.get('densidade_drenagem_km_km2'),2)} km/km²)"
      + (f"; por ordem de Strahler: {', '.join(f'{k}ª {n(v,1)} km' for k, v in hid.get('por_strahler', {}).items())}" if hid.get("por_strahler") else "")
      + f", e {nas.get('n')} nascentes ({n(nas.get('por_km2'),2)} por km², início dos trechos de 1ª ordem) {C('iat_hidro')}."
      + (f" Cursos nomeados: {', '.join(hid['nomeados'][:15])}." if hid.get("nomeados") else ""))
    fatos("qualidade_agua")

    H("5. Clima")
    if cn.get("meses"):
        la = cn.get("linha_ano") or [None] * 8
        mx = max(cn["meses"], key=lambda m: cn["meses"][m]["prec"]); mn = min(cn["meses"], key=lambda m: cn["meses"][m]["prec"])
        P(f"Pela estação de {(cn.get('estacao') or '').title()} do IAPAR/IDR-Paraná (código {cn.get('codigo')}, {cn.get('altitude_m')} m, período {cn.get('periodo')}), a precipitação média anual é de "
          f"{n(cn.get('prec_anual_mm'))} mm e a temperatura média anual de {n(cn.get('tmed_anual'),1)} °C; o mês mais chuvoso é {MESES.get(mx, mx)} ({n(cn['meses'][mx]['prec'])} mm) e o mais seco, "
          f"{MESES.get(mn, mn)} ({n(cn['meses'][mn]['prec'])} mm) {C('idr_normais')}.")
    if bd.get("normal") or bd.get("pr"):
        P(f"Na grade BR-DWGD, o município de {mun} tem normal 1990-2019 de {n(bd.get('pr'))} mm de chuva, {n(bd.get('tmed'),1)} °C, evapotranspiração de referência de {n(bd.get('eto'))} mm "
          f"e {pl(bd.get('mesesDeficit'), 'mês', 'meses')} com déficit hídrico {C('brdwgd')}.")
    if era:
        P(f"A reanálise ERA5-Land no centroide indica {n(era.get('prec_anual_mm'))} mm/ano e {n(era.get('tmed'),1)} °C (1991-2020), com {era.get('ano_mais_seco')} como o ano mais seco e "
          f"{era.get('ano_mais_chuvoso')} como o mais chuvoso {C('era5')}.")
    fatos("eventos")
    FIG("g09_climograma", 15); FIG("g10_chuva_anual", 15)

    H("6. Uso e cobertura da terra")
    if uso:
        P(f"O mapeamento do IAT (2012-2016) mostra: {', '.join(f'{k.lower()} {n(v['ha'])} ha ({pc(v['pct'])})' for k, v in uso.items())} {C('geopr')}. "
          + (f"A floresta nativa, com {uso_pct('Floresta Nativa')} da área, fica abaixo de 20%, patamar de referência da Reserva Legal por imóvel {C('lei12651')}. " if uso.get("Floresta Nativa", {}).get("pct", 0) < 20 else "")
          + narr("uso"))
    P(f"Uso em APP. Na APP mínima (30 m de cada margem dos cursos d'água e raio de 50 m das nascentes) há {n(app.get('area_ha'),1)} ha de uso não natural: "
      f"{', '.join(f'{k} {n(v['ha'],1)} ha' for k, v in app.get('por_classe', {}).items()) or 'nenhum'} {C('geopr')}; {C('lei12651')}. "
      + (f"Pivôs centrais somam {n(D['pivos']['area_ha'])} ha em {D['pivos']['n']} pivôs. " if g(D, "pivos", "n") else ""))
    FIG("02_uso_solo", 15); FIG("g01_uso_solo", 13); FIG("g05_app", 12); FIG("07_pressoes", 15)

    H("7. Escoamento superficial e estradas")
    P(f"O modelo D8 sobre o MDE ALOS identifica {n(ec.get('cruzamentos_estrada_n'))} pontos em que caminhos de enxurrada com mais de 5 ha a montante cruzam estradas, candidatos a ponto crítico de erosão "
      f"e aporte de sedimento, e {n(ec.get('depressoes_n'))} depressões ({n(ec.get('depressoes_ha'),1)} ha) {C('whitebox')}; {C('alos')}. É um modelo pelo relevo, sem bueiros, terraços nem drenagem de estrada: "
      f"serve para orientar a visita de campo. {narr('estradas')}")
    if ec.get("cruzamentos_top"):
        TAB("Cruzamentos estrada x enxurrada com maior área drenada", ["Área a montante (ha)", "Declividade (%)", "Lat, lon"],
            [[n(c["area_montante_ha"], 1), n(c["declividade_pct"], 1), f"{c['lat']}, {c['lon']}"] for c in ec["cruzamentos_top"][:10]], f"{C('whitebox')}; estradas {C('osm')}")
    FIG("09_escoamento", 15)

    H("8. Estrutura fundiária, produção e sociedade")
    if car:
        P(f"CAR. {n(car.get('n_imoveis'))} imóveis ativos no SICAR tocam o perímetro e cobrem {n(car['area_dentro_bacia_ha'])} ha ({pc(car['pct_bacia_coberta'])} do perímetro); por classe de módulos fiscais (as classes somam um pouco mais porque há imóveis sobrepostos), "
          f"{', '.join(f'{k} MF: {pl(v.get("n"), "imóvel", "imóveis")} e {n(v["ha_na_bacia"])} ha' for k, v in car['por_modulos_fiscais'].items())} {C('sicar')}. O módulo fiscal de {mun} é de {g(M,'modulo_fiscal','mf') or 'n.d.'} ha {C('incra_mf')}. "
          + (f"Situação da análise: {'; '.join(f'{k}: {n(v)}' for k, v in car['por_condicao'].items())}. O CAR é autodeclaratório e não substitui o cadastro fundiário." if car.get("por_condicao") else ""))
        if car.get("imoveis"):
            TAB(f"Imóveis do CAR com maior área no perímetro (20 de {n(car['n_imoveis'])}; lista completa na ficha on-line)", ["Código do imóvel", "Município", "Área declarada (ha)", "Na área (ha)", "MF", "Condição"],
                [[r["cod_imovel"], r["municipio"], n(r["area_ha"]), n(r["ha_bacia"]), n(r["m_fiscal"]), r["condicao"]] for r in car["imoveis"][:20]], "SICAR/SFB, imóveis ativos; tratamento IDR-Paraná.")
    caf, ex = D.get("caf", {}), D.get("adapar_exploracoes", {})
    P((f"Agricultura familiar e pecuária. O CAF registra menos de 3 unidades familiares dentro do perímetro (detalhes suprimidos, LGPD) {C('caf')}. " if caf.get("faixa") else f"Agricultura familiar e pecuária. O CAF registra {n(caf.get('n'))} unidades familiares ({n(caf.get('area_ha'))} ha declarados) dentro do perímetro {C('caf')}. ")
      + (f"A ADAPAR cadastra {n(ex.get('n_pontos'))} propriedades com exploração pecuária ({', '.join(f'{k} {n(v)}' for k, v in list(ex.get('por_atividade', {}).items())[:6])}) {C('adapar')}. " if ex else "")
      + (f"Há {n(g(D,'fontes_protegidas','n'))} fontes protegidas pelo IDR-Paraná, {n(g(D,'urs_getec','n'))} unidades de referência e {pl(g(D,'agroindustrias_idr','n'), 'agroindústria cadastrada', 'agroindústrias cadastradas')} {C('idr')}." ))
    FIG("06_car_territorios", 15); FIG("g06_car", 13); FIG("g07_exploracoes", 13)
    terr = [(k, D.get(k)) for k in ["ucs", "ucs_federais", "assentamentos", "terras_indigenas", "quilombolas", "faxinais_territorios"] if D.get(k)]
    if terr:
        P("Territórios e áreas protegidas: " + "; ".join(f"{ROTULO_TERR.get(k, k)}: " + ", ".join(f"{x['nome']} ({n(x['ha'])} ha)" for x in v) for k, v in terr) + f" {C('territorios')}.")
    fatos("socioeconomia")
    cs = M.get("censos", {})
    if cs:
        y0, y1 = min(cs), max(cs)
        P(f"No município de {mun}, a população passou de {n(cs[y0].get('Total'))} habitantes em {y0} para {n(cs[y1].get('Total'))} em {y1}, com a rural indo de {n(cs[y0].get('Rural'))} para {n(cs[y1].get('Rural'))} {C('censo_parana')}.")
    vb = M.get("vbp_serie", {})
    if vb:
        y1 = max(vb); prod = list(vb[y1].get("top_produtos", {}).items())[:5]; cad = list(vb[y1]["por_cadeia"].items())[:3]
        P(f"O VBP agropecuário de {mun} foi de R$ {n(vb[y1]['total']/1e6,1)} milhões em {y1}. "
          + (f"Os principais produtos foram {', '.join(f'{k.capitalize()} (R$ {n(v/1e6,1)} mi)' for k, v in prod)}. " if prod else "")
          + f"Por cadeia produtiva, que soma vários produtos, a ordem é {', '.join(f'{k} (R$ {n(v/1e6,1)} mi)' for k, v in cad)} {C('vbp')}.")
    vp = D.get("vbp_produtos") or {}
    if vp.get("top_produtos") and vp.get("n_municipios", 1) > 1:
        P(f"Somando os {vp['n_municipios']} municípios que tocam a área (municípios inteiros), o VBP agropecuário de {vp['ano']} foi de R$ {n(vp['total']/1e6,1)} milhões; "
          f"os principais produtos foram {', '.join(f'{t['produto']} (R$ {n(t['valor']/1e6,1)} mi, {pc(t['pct'])})' for t in vp['top_produtos'][:5])} {C('vbp')}.")
    if vp.get("top_produtos"):
        TAB(f"Principais produtos do VBP agropecuário, {vp['ano']}" + (" (soma dos municípios da área)" if vp.get("n_municipios", 1) > 1 else f" ({mun})"),
            ["Produto", "VBP (R$ mi)", "% do total"], [[t["produto"], n(t["valor"] / 1e6, 1), pc(t["pct"])] for t in vp["top_produtos"]],
            f"{C('vbp')}. Municípios inteiros, não só a parte dentro do perímetro.")
        FIG("g13_vbp_produtos", 14)
    cg = M.get("caged_agro", {})
    if cg:
        yc = sorted(cg)[-2] if len(cg) > 1 else max(cg)
        P(f"O emprego formal na agropecuária de {mun} teve saldo de {n(cg[yc]['saldo'])} vagas em {yc} {C('caged')}.")
    ps = M.get("protecao_social", {})
    if ps.get("cad_familias"):
        P(f"Proteção social em {mun}: {n(ps.get('cad_familias'))} famílias no CadÚnico e {n(ps.get('pbf_familias'))} no Bolsa Família {C('mds')}.")
    fatos("saude"); P(narr("agrotoxicos"))
    ag = D.get("agrotoxicos") or {}
    if ag.get("cobertura") is False:
        P(f"Agrotóxicos: {ag['nota']} {C('adapar_receit')}")
    elif ag.get("faixa"):
        P(f"Agrotóxicos: menos de 3 receituários no perímetro (detalhes suprimidos, LGPD) {C('adapar_receit')}.")
    elif ag.get("n_receituarios"):
        P(f"Agrotóxicos. {n(ag['n_receituarios'])} receituários agronômicos têm ponto dentro do perímetro, com {n(ag['ingredientes_unicos'])} ingredientes ativos; os mais receitados são "
          + ", ".join(f"{k} ({n(v)})" for k, v in list((ag.get('top_ingredientes') or {}).items())[:6]) + f" {C('adapar_receit')}. {ag.get('nota', '')}")
        TAB("Receituários de agrotóxicos por classe de uso", ["Classe", "Receituários", "kg", "L"],
            [[k, n(v["n"]), n(v["kg"]), n(v["L"])] for k, v in (ag.get("por_classe") or {}).items()], C("adapar_receit"))
        FIG("g16_agrotoxicos", 13); FIG("g17_ingredientes", 13)
    FIG("g11_populacao", 13); FIG("g12_vbp", 15); FIG("g14_caged", 13)

    H("9. Infraestrutura")
    P(f"A malha viária soma {n(es.get('km'),1)} km ({n(es.get('densidade_km_km2'),2)} km/km²; {', '.join(f'{k} {n(v,1)} km' for k, v in es.get('por_classe', {}).items())}) {C('osm')}, com "
      f"{n(es.get('rodovias_km'),1)} km de rodovias" + (f" ({', '.join(es['nomeadas'][:6])})" if es.get("nomeadas") else "") + f" e {n(D.get('ferrovias_km'),1)} km de ferrovias. "
      f"A rede de distribuição tem {', '.join(f'{k} kV {n(v,1)} km' for k, v in en.get('distribuicao_km_por_tensao_kv', {}).items()) or 'n.d.'}; transmissão {n(en.get('transmissao_km'),1)} km; "
      f"{n(en.get('gd_solar_n'))} sistemas de geração solar distribuída ({n(en.get('gd_solar_kw'))} kW) {C('aneel')}. "
      + (f"Há {pl(len(D['armazens']), 'armazém', 'armazéns')} da CONAB. " if D.get("armazens") else "")
      + (f"Conectividade: {D['conectividade']['torres_n']} estações rádio base e {n(D['conectividade']['sem_cobertura_ha'])} ha sem cobertura {C('anatel')}." if D.get("conectividade") else ""))
    FIG("08_infraestrutura", 15)

    H("10. Análise e síntese para o PSH")
    S = D.get("sintese") or {}
    if S:
        if S.get("territorio", {}).get("texto"): P(S["territorio"]["texto"])
        TAB("Indicadores da área comparados entre as 31 bacias do PSH", ["Tema", "Nível", "O que os dados mostram"],
            [[x["tema"], x["nivel"], x["texto"]] for x in S.get("destaques", [])], S.get("nota", ""))
        if S.get("prioridades"):
            P("Frentes do PSH indicadas pelos dados (validar em campo):")
            for p_ in S["prioridades"]: BUL(f"{p_['frente']} ({p_['por']}).")
    else:
        BUL(f"Erosão e sedimento: {pc(100*acima15/A)} da área acima de 15% de declividade e {n(ec.get('cruzamentos_estrada_n'))} estradas cortando caminhos de enxurrada {C('alos')}; {C('whitebox')}.")
    for b in NARR.get("riscos", []): BUL(b)

    H("11. Como reproduzir")
    P(f"py -3.12 scripts/recortar.py; py -3.12 scripts/relevo.py; py -3.12 scripts/caracterizar.py --slug {ID['slug']}; py -3.12 scripts/caracterizar_docx.py saida/{ID['slug']}. "
      f"O OSINT fica em scripts/osint/{ID['slug']}.json. Dados brutos em dados.json e perimetro.geojson; figuras em figuras/.")

    H("Referências")
    for i, k in enumerate(USADAS, 1): P(f"[{i}] {REFS[k]['ref']}", size=9)
    P("Fundos cartográficos dos mapas: " + REFS["esri"]["ref"], size=8.5, italic=True)
    nome_arq = re.sub(r'[\\/:*?"<>|]', "", f"Pré-diagnóstico PSH - {nome}") + ".docx"
    out = pasta / nome_arq
    doc.save(out)
    txt = "\n".join(p.text for p in doc.paragraphs)
    assert not re.search(r"Ã[©£§µ¡³ª]|â€|�", txt), "codificação UTF-8 comprometida"
    D.setdefault("arquivos", {})["docx"] = nome_arq
    (pasta / "dados.json").write_text(json.dumps(D, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    for a in sorted(set(AVISOS)): print("  aviso:", a)
    print("OK ->", out.name, f"| {len(USADAS)} refs, {NF[0]} figuras, {NT[0]} tabelas, {len(txt.split())} palavras")


if __name__ == "__main__":
    pastas = sorted(p.parent for p in (REPO / "saida").glob("*/dados.json")) if "--todas" in sys.argv else [Path(a).resolve() for a in sys.argv[1:]]
    for p in pastas:
        try: gerar(p)
        except Exception as e: print("ERRO", p.name, type(e).__name__, e)
