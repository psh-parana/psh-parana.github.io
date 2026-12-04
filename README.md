# PSH Paraná · áreas prioritárias

Site (GitHub Pages): https://psh-parana.github.io

Mapa interativo e pré-diagnóstico das áreas prioritárias do Programa de Segurança Hídrica do Paraná (PSH): 27 bacias de manancial, 4 bacias de alta demanda hídrica e 5 recortes regionais (Noroeste Expandido 116 e 136 municípios, Grandes Bacias, municípios das bacias de manancial e municípios das bacias de alta demanda).

## O programa

O Programa de Segurança Hídrica do Paraná (PSH) é uma iniciativa do Governo do Estado com apoio do Banco Mundial, com o objetivo de promover a segurança hídrica para usos múltiplos no Paraná, no contexto das mudanças climáticas.

- **Financiamento:** US$ 263 milhões, sendo US$ 186 milhões de empréstimo do BIRD (Banco Mundial) e US$ 77 milhões de contrapartida do Estado ([comunicado do Banco Mundial, 26/08/2026](https://www.worldbank.org/en/news/press-release/2026/08/26/world-bank-group-backs-water-security-and-agricultural-resilience-in-brazil-s-para); [AEN](https://www.parana.pr.gov.br/aen/Noticia/Nova-etapa-Estado-e-Banco-Mundial-se-reunem-para-avancar-no-Programa-de-Seguranca)).
- **Instituições:** SEPL, SEAB, IDR-Paraná, ADAPAR, IAT e Sanepar; SECID e SEDEST nas políticas relacionadas.
- **Áreas prioritárias:** bacias de manancial de abastecimento público e bacias de alta demanda hídrica no noroeste. O IDR-Paraná responde por ATER, capacitação, manejo do solo e da água, saneamento e dejetos nas propriedades e estradas rurais.
- **Papel deste repositório:** bases oficiais recortadas por área e pré-diagnóstico de cada bacia, como subsídio ao diagnóstico das bacias de manancial e de alta demanda hídrica feito com o IAT (metodologia aplicada primeiro no Ribeirão Araras, Paranavaí).

## Estrutura

- `index.html` lista das áreas · `map.html` mapa (Leaflet + 3D Cesium) · `ficha.html?area=<slug>` pré-diagnóstico · `painel.html` comparativo · `regional.html?area=<slug>` painel regional · `metodo.html` método e fontes.
- `data/` camadas recortadas (`*.geojson_part-NNN.gz`, EPSG:4674, campo `areas`) e `manifest.json`.
- `saida/<slug>/` `dados.json`, figuras, OSINT e relatório `.docx` de cada bacia.
- `scripts/` pipeline: `areas.py` → `recortar.py` → `relevo.py` → `sisagua.py` → `saude_saneamento.py` → `esgoto_setores.py` → `caracterizar.py` → `outorgas.py` → `sintese.py` → `caracterizar_docx.py` → `publicar.py`. OSINT em `scripts/osint/<slug>.json`.

Fontes: bases oficiais (Ministério da Saúde/Vigiagua-SISAGUA, SIMEPAR/InfoHidro, DATASUS/SIH, IBGE, IAT, INCRA, FUNAI, MMA, ANEEL, EPE, Anatel, CONAB, SFB/SICAR, MDS, SEAB/DERAL, MTE, ADAPAR, MDA/CAF, ALOS PALSAR, OpenStreetMap), tratadas pelo IDR-Paraná. Os caminhos locais de entrada estão nos scripts.

LGPD: bases com dado pessoal entram só agregadas por perímetro; nenhum dado pessoal é publicado.

IDR-Paraná · DEPLAN · Planejamento e Inteligência de Dados.
