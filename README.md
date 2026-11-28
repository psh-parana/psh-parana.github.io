# PSH Paraná · áreas prioritárias

Site (GitHub Pages): https://psh-parana.github.io

Mapa interativo e pré-diagnóstico das áreas prioritárias do Programa de Segurança Hídrica do Paraná (PSH): 27 bacias de manancial, 4 bacias de alta demanda hídrica e 3 recortes regionais (Noroeste Expandido 116 e 136 municípios, Grandes Bacias).

- `index.html` lista das áreas · `map.html` mapa (Leaflet + 3D Cesium) · `ficha.html?area=<slug>` pré-diagnóstico · `painel.html` comparativo · `regional.html?area=<slug>` painel regional · `metodo.html` método e fontes.
- `data/` camadas recortadas (`*.geojson_part-NNN.gz`, EPSG:4674, campo `areas`) e `manifest.json`.
- `saida/<slug>/` `dados.json`, figuras, OSINT e relatório `.docx` de cada bacia.
- `scripts/` pipeline: `areas.py` → `recortar.py` → `relevo.py` → `caracterizar.py` → `caracterizar_docx.py` → `publicar.py`. OSINT em `scripts/osint/<slug>.json`.

Fontes locais: repositórios vizinhos `datageo-command`, `censo-parana`, `vbp-parana`, `precos-de-terras`, `emprego-agro-parana`, e bases estaduais no H: (uso do solo IAT 2012-2016, rede otto IAT 2020, MDE ALOS 12,5 m, solos).

LGPD: bases com dado pessoal entram só agregadas por perímetro; nenhum dado pessoal é publicado.

IDR-Paraná · DEPLAN · Planejamento e Inteligência de Dados.
