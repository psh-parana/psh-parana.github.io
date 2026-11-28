# PSH Paraná · áreas prioritárias

Site (GitHub Pages): https://psh-parana.github.io

Mapa interativo e pré-diagnóstico das áreas prioritárias do Programa de Segurança Hídrica do Paraná (PSH): 27 bacias de manancial, 4 bacias de alta demanda hídrica e 3 recortes regionais (Noroeste Expandido 116 e 136 municípios, Grandes Bacias).

- `index.html` lista das áreas · `map.html` mapa (Leaflet + 3D Cesium) · `ficha.html?area=<slug>` pré-diagnóstico · `painel.html` comparativo · `regional.html?area=<slug>` painel regional · `metodo.html` método e fontes.
- `data/` camadas recortadas (`*.geojson_part-NNN.gz`, EPSG:4674, campo `areas`) e `manifest.json`.
- `saida/<slug>/` `dados.json`, figuras, OSINT e relatório `.docx` de cada bacia.
- `scripts/` pipeline: `areas.py` → `recortar.py` → `relevo.py` → `caracterizar.py` → `caracterizar_docx.py` → `publicar.py`. OSINT em `scripts/osint/<slug>.json`.

Fontes: bases oficiais (IBGE, IAT, INCRA, FUNAI, MMA, ANEEL, EPE, Anatel, CONAB, SFB/SICAR, MDS, SEAB/DERAL, MTE, ADAPAR, MDA/CAF, ALOS PALSAR, OpenStreetMap), tratadas pelo IDR-Paraná. Os caminhos locais de entrada estão nos scripts.

LGPD: bases com dado pessoal entram só agregadas por perímetro; nenhum dado pessoal é publicado.

IDR-Paraná · DEPLAN · Planejamento e Inteligência de Dados.
