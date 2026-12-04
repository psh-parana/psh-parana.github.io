#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sintese.py - análise e síntese de cada bacia, comparando os indicadores entre as 31 áreas do PSH.

Lê saida/*/dados.json (depois de caracterizar.py), calcula indicadores normalizados (%, por km²), coloca cada bacia
numa posição entre as 31 e grava em cada dados.json o bloco "sintese":
  - territorio: municípios e a parte de cada um na área;
  - destaques: por tema, texto com o número, a posição entre as 31 e o nível (alto/médio/baixo, terços da distribuição);
  - prioridades: frentes do PSH indicadas pelos indicadores em nível alto (indicação para validar em campo, não laudo).
Rodar antes de caracterizar_docx.py e publicar.py.
Uso: py -3.12 scripts/sintese.py
"""
import json, sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
REPO = Path(__file__).resolve().parent.parent
MIN_DOM_RURAL = 20  # abaixo disso a % de fossa rural de uma bacia é instável


def num(x):
    dec = 1 if not isinstance(x, (int, float)) or x == 0 or abs(x) >= 1 else 2  # 0,027 t/km² não pode virar "0,0"
    return f"{x:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".") if isinstance(x, (int, float)) else "n.d."


def g(d, *ks):
    for k in ks:
        d = d.get(k) if isinstance(d, dict) else None
    return d


def indicadores(D):
    """{chave: valor} normalizados; None quando a bacia não tem o dado."""
    area = (g(D, "identificacao", "area_ha") or sum(m["ha"] for m in D.get("municipios_area") or []) or None)
    km2 = area / 100 if area else None
    dec = D.get("declividade") or {}
    uso = D.get("uso_solo") or {}
    eb = g(D, "esgoto_bacia", "rural") or {}
    ss = (D.get("saude_saneamento") or {}).get("municipios") or []
    pop_w = [(m.get("taxa_intestinais_10mil_ano"), (next((x.get("pop") for x in D.get("municipios_area", []) if x["cod"] == m["cod"]), None) or 0)) for m in ss]
    pw = [(t, p) for t, p in pop_w if t is not None and p]
    vig = g(D, "sisagua", "vigilancia_municipios", "Coliformes totais", "SAI") or {}
    car = D.get("car") or {}
    sg = D.get("outorgas_sigarh") or {}
    sit = sg.get("por_situacao") or {}
    ih = D.get("infohidro") or {}
    return {
        "decl15": sum(v["pct"] for k, v in dec.items() if k in ("015a025", "025a045", "045a100")) if dec else None,
        "floresta": g(uso, "Floresta Nativa", "pct"),
        "app": 100 * g(D, "conflito_app", "area_ha") / area if area and g(D, "conflito_app", "area_ha") is not None else None,
        "enxurrada": g(D, "escoamento", "cruzamentos_estrada_n") / km2 if km2 and g(D, "escoamento", "cruzamentos_estrada_n") is not None else None,
        "fossa_rural": eb.get("pct_fossa_rudimentar") if (eb.get("domicilios") or 0) >= MIN_DOM_RURAL else None,
        "internacoes": sum(t * p for t, p in pw) / sum(p for _, p in pw) if pw else None,
        "coliformes_sai": vig.get("pct_fora") if vig.get("n") else None,
        "agrotoxico": g(ih, "agrotoxico", "t_km2_ano"),
        # denominador = soma das classes (imóveis do CAR se sobrepõem; a união area_dentro_bacia_ha é 1-3% menor e as frações não fechariam 100%)
        "pequenos": 100 * g(car, "por_modulos_fiscais", "0-4", "ha_na_bacia") / sum(v["ha_na_bacia"] for v in car["por_modulos_fiscais"].values()) if car.get("area_dentro_bacia_ha") else None,
        "irregulares": 100 * (sg["irregulares"] if sg.get("irregulares") is not None else sit.get("IRREGULAR", 0)) / sg["n"] if sg.get("n") else None,
    }


# chave: (tema, maior é pior?, texto com {v}, frente do PSH quando o nível é alto)
TEMAS = {
    "decl15": ("Relevo e erosão", True, "{v}% da área tem declividade acima de 15%", "conservação de solo e água (terraceamento, plantio em nível)"),
    "enxurrada": ("Estradas e enxurrada", True, "{v} pontos por km² onde estrada corta caminho de enxurrada", "adequação de estradas rurais (bigodes, caixas de retenção, bueiros)"),
    "floresta": ("Cobertura florestal", False, "floresta nativa cobre {v}% da área", "restauração florestal e corredores de vegetação"),
    "app": ("APP", True, "{v}% da área é uso antrópico dentro de APP", "recomposição de APP de rios e nascentes"),
    "fossa_rural": ("Saneamento rural", True, "{v}% dos domicílios rurais usam fossa rudimentar", "saneamento rural (fossa séptica, biodigestor, círculo de bananeiras)"),
    "coliformes_sai": ("Água de consumo", True, "{v}% das amostras de soluções individuais (poços, minas) com coliformes nos municípios", "proteção de fontes e poços e desinfecção da água"),
    "internacoes": ("Saúde", True, "{v} internações por doenças intestinais por 10 mil hab./ano nos municípios (média ponderada pela população)", "ações integradas de saneamento e saúde com os municípios"),
    "agrotoxico": ("Agrotóxicos", True, "{v} t/km²/ano de agrotóxico estimado na área do manancial (InfoHidro)", "manejo integrado e redução de agroquímicos perto da captação"),
    "pequenos": ("Estrutura fundiária", True, "{v}% da área do CAR está em imóveis de até 4 módulos fiscais", "ATER para agricultura familiar e adesão ao PSH"),
    "irregulares": ("Outorgas", True, "{v}% dos registros do SIGARH estão irregulares", "regularização de usos da água com o IAT"),
}


ORDEM = {"baixo": 0, "médio": 1, "alto": 2}


def nivel_absoluto(k, v, D):
    """Referências fixas, quando existem; None = só a posição relativa vale."""
    if k == "fossa_rural":
        return ("alto", "metade ou mais dos domicílios rurais") if v >= 50 else ("médio", "acima de um quarto") if v >= 25 else None
    if k == "coliformes_sai":
        return ("alto", "uma em cada cinco amostras ou mais") if v >= 20 else ("médio", "acima de 10%") if v >= 10 else None
    if k == "internacoes":
        pr = g(D, "saude_saneamento", "taxa_pr_intestinais_10mil_ano")
        if pr:
            return ("alto", f"25% ou mais acima da taxa do Paraná, {num(pr)}") if v >= 1.25 * pr else ("médio", f"acima da taxa do Paraná, {num(pr)}") if v > pr else None
    if k == "floresta":
        return ("alto", "abaixo de 10%") if v < 10 else ("médio", "abaixo dos 20% de reserva legal da Mata Atlântica") if v < 20 else None
    return None


def main():
    arqs = sorted(REPO.glob("saida/*/dados.json"))
    DS = {f: json.loads(f.read_text(encoding="utf-8")) for f in arqs}
    DS = {f: D for f, D in DS.items() if g(D, "identificacao", "tipo") in ("manancial", "alta_demanda")}
    IND = {f: indicadores(D) for f, D in DS.items()}
    for f, D in DS.items():
        dest, prio = [], []
        for k, (tema, pior_maior, txt, frente) in TEMAS.items():
            v = IND[f][k]
            if v is None:
                continue
            vals = sorted((IND[x][k] for x in IND if IND[x][k] is not None), reverse=pior_maior)
            pos = vals.index(v) + 1  # 1 = situação mais crítica entre as bacias com o dado
            n = len(vals)
            rel = "alto" if pos <= n / 3 else "médio" if pos <= 2 * n / 3 else "baixo"
            ab = nivel_absoluto(k, v, D)
            nivel = max([rel] + ([ab[0]] if ab else []), key=ORDEM.get)
            if k == "internacoes" and g(D, "saude_saneamento", "taxa_pr_intestinais_10mil_ano"):
                nivel = ab[0] if ab else "baixo"  # aqui a referência que importa é a taxa do Paraná, não a posição
            dest.append({"tema": tema, "indicador": k, "valor": round(v, 2), "posicao": pos, "n": n, "nivel": nivel, "nivel_relativo": rel,
                         "referencia": ab[1] if ab else None,
                         "texto": txt.format(v=num(v)) + f" ({pos}ª situação mais crítica entre {n} bacias" + (f"; {ab[1]}" if ab else "") + ")"})
            if nivel == "alto":
                prio.append({"frente": frente, "por": tema})
        ma = sorted(D.get("municipios_area") or [], key=lambda m: -m["ha"])
        terr = {"n_municipios": len(ma), "municipios": [{"nome": m["nome"], "ha": m["ha"], "pct_da_area": m.get("pct_da_area"), "pct_mun": m["pct_mun"]} for m in ma],
                "texto": (f"A área tem {num(sum(m['ha'] for m in ma))} ha em {len(ma)} " + ("município" if len(ma) == 1 else "municípios") + ": "
                          + "; ".join(f"{m['nome']} {num(m.get('pct_da_area'))}% da área ({num(m['ha'])} ha, {num(m['pct_mun'])}% do município)" for m in ma[:5])
                          + ("; demais com menos área" if len(ma) > 5 else "") + ".") if ma else ""}
        D["sintese"] = {"territorio": terr, "destaques": sorted(dest, key=lambda x: (x["nivel"] != "alto", x["posicao"] / x["n"])),
                        "prioridades": prio,
                        "nota": "Posição: 1ª = situação mais crítica entre as bacias que têm o dado (manancial e alta demanda juntas). Nível: o mais grave entre o terço da distribuição e, onde há, uma referência fixa (fossa rudimentar rural, coliformes em poços e minas, taxa de internação do Paraná, 20% de reserva legal). "
                                "As frentes são indicações a partir dos dados públicos, para validar em campo com a equipe local; não substituem o diagnóstico participativo."}
        f.write_text(json.dumps(D, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("síntese gravada em", len(DS), "áreas")


if __name__ == "__main__":
    main()
