(() => {
  'use strict';

  const turf = window.turf;
  const pako = window.pako;

  const params = new URLSearchParams(window.location.search);
  let selectedRegion = (params.get('area') || '').trim();   // slug da área prioritária ('' = todas)
  const normalizedRegion = selectedRegion.toLowerCase();

  const FILTER_FIELDS = {
    region: 'Regional IDR',
    municipality: 'NomeMunicipio',
    manancial: 'Manancial'
  };

  const FILTER_ALIASES = {
    region: ['Regional', 'regional', 'regional i', 'Regional_I', 'RegionalI', 'regional_i', 'Regional IDR', 'Regional_IDR'],
    municipality: ['municipio'],
    manancial: ['manancial']
  };

  const DEFAULT_CATEGORY_COLORS = [
    '#1f77b4', '#ff7f0e', '#2ca02c', '#d62728', '#9467bd', '#8c564b',
    '#e377c2', '#7f7f7f', '#bcbd22', '#17becf', '#3182bd', '#31a354',
    '#e6550d', '#636363', '#bdbdbd', '#393b79', '#637939', '#8c6d31',
    '#843c39', '#7b4173'
  ];

  const POINT_LAYER_PRESETS = {
    nascentes: { fill: '#0ea5e9', stroke: '#0369a1', label: 'N', fontSize: 11, legendFontSize: 10 },
    aves: { fill: '#facc15', stroke: '#b45309', label: 'Av', fontSize: 10, legendFontSize: 9 },
    bovinos: { fill: '#22c55e', stroke: '#15803d', label: 'Bo', fontSize: 10, legendFontSize: 9 },
    bubalinos: { fill: '#a855f7', stroke: '#5b21b6', label: 'Bu', fontSize: 10, legendFontSize: 9 },
    caf: { fill: '#6366f1', stroke: '#3730a3', label: 'CAF', fontSize: 8, legendFontSize: 7 },
    educacao: { fill: '#06b6d4', stroke: '#0e7490', label: 'Ed', fontSize: 10, legendFontSize: 9 },
    sigarh: { fill: '#fb7185', stroke: '#be123c', label: 'SG', fontSize: 9, legendFontSize: 8 },
    suinos: { fill: '#ef4444', stroke: '#991b1b', label: 'Su', fontSize: 10, legendFontSize: 9 },
    urs: { fill: '#ef5555', stroke: '#881b1b', label: 'UR', fontSize: 10, legendFontSize: 9 },
    transectos: { fill: '#f97316', stroke: '#9a3412', label: 'T', fontSize: 11, legendFontSize: 10 },
    energia_estruturas: { fill: '#eab308', stroke: '#713f12', label: 'E', fontSize: 10, legendFontSize: 9 },
    postes: { fill: '#a16207', stroke: '#57330a', label: '', fontSize: 8, legendFontSize: 7 },
    transformadores: { fill: '#dc2626', stroke: '#7f1d1d', label: 'Tr', fontSize: 9, legendFontSize: 8 },
    armazens: { fill: '#c9a24b', stroke: '#7a4a12', label: 'Az', fontSize: 10, legendFontSize: 9 },
    unidades_idr: { fill: '#5e3d8f', stroke: '#3b2361', label: 'ID', fontSize: 10, legendFontSize: 9 },
    cnpj_agro: { fill: '#d98f4a', stroke: '#8c3d1f', label: '', fontSize: 8, legendFontSize: 7 }
  };

  const pointIconCache = new Map();
  const pointBillboardCache = new Map();

  const SLOPE_CLASSES = ['000a003', '003a008', '008a015', '015a025', '025a045', '045a100', '>100'];
  const SLOPE_COLORS = ['#f7fcfd', '#ccece6', '#66c2a4', '#41ae76', '#238b45', '#006d2c', '#00441b'];
  const SLOPE_PALETTE = Object.fromEntries(SLOPE_CLASSES.map((cls, idx) => [cls, SLOPE_COLORS[idx] || '#444444']));
  const SLOPE_LABELS = {
    '000a003': '0% a 3%',
    '003a008': '3% a 8%',
    '008a015': '8% a 15%',
    '015a025': '15% a 25%',
    '025a045': '25% a 45%',
    '045a100': '45% a 100%',
    '>100': '> 100%'
  };

  const ALTIMETRY_CLASSES = [
    '0 a 100 m',
    '100 a 200 m',
    '200 a 300 m',
    '300a 400 m',
    '400 a 500 m',
    '500 a 600 m',
    '600 a 700 m',
    '700 a 800 m',
    '800 a 900 m',
    '900 a 1000 m',
    '1000 a 1100 m',
    '1100 a 1200 m',
    '1200 a 1300 m',
    '1300 a 1400 m'
  ];
  const ALTIMETRY_COLORS = [
    '#1d4f91',
    '#2763a5',
    '#2f79b3',
    '#3b90b7',
    '#4aa7b3',
    '#66bfa8',
    '#85d090',
    '#a9dd7f',
    '#cde87a',
    '#e8f07c',
    '#f6d776',
    '#f3b555',
    '#ed8a3b',
    '#e85c28'
  ];
  const ALTIMETRY_PALETTE = Object.fromEntries(
    ALTIMETRY_CLASSES.map((cls, idx) => [cls, ALTIMETRY_COLORS[idx] || '#6b7280'])
  );

  function escapeHtml(value) {
    return `${value ?? ''}`
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;');
  }

  function findNumericCoordinate(node) {
    if (!node) return null;
    if (Array.isArray(node)) {
      if (typeof node[0] === 'number' && typeof node[1] === 'number') {
        return node;
      }
      for (const item of node) {
        const match = findNumericCoordinate(item);
        if (match) return match;
      }
    }
    return null;
  }

  function extractSampleCoordinate(geometry) {
    if (!geometry) return null;
    if (geometry.type === 'GeometryCollection') {
      for (const inner of geometry.geometries || []) {
        const match = extractSampleCoordinate(inner);
        if (match) return match;
      }
      return null;
    }
    return findNumericCoordinate(geometry.coordinates);
  }

  function geometryIsProjected(geometry) {
    const sample = extractSampleCoordinate(geometry);
    if (!sample) return false;
    const [x, y] = sample;
    return Math.abs(x) > 200 || Math.abs(y) > 90;
  }

  const WEB_MERCATOR_RADIUS = 6378137;
  const RAD2DEG = 180 / Math.PI;

  function mercatorToLon(x) {
    if (!Number.isFinite(x)) return 0;
    return (x / WEB_MERCATOR_RADIUS) * RAD2DEG;
  }

  function mercatorToLat(y) {
    if (!Number.isFinite(y)) return 0;
    const latRad = 2 * Math.atan(Math.exp(y / WEB_MERCATOR_RADIUS)) - Math.PI / 2;
    const latDeg = latRad * RAD2DEG;
    return Math.max(Math.min(latDeg, 90), -90);
  }

  function transformCoordsToWgs84(coords) {
    if (!Array.isArray(coords)) return coords;
    if (coords.length >= 2 && typeof coords[0] === 'number' && typeof coords[1] === 'number') {
      const lon = mercatorToLon(coords[0]);
      const lat = mercatorToLat(coords[1]);
      if (coords.length > 2) {
        return [lon, lat, ...coords.slice(2)];
      }
      return [lon, lat];
    }
    return coords.map(transformCoordsToWgs84);
  }

  function reprojectGeometryToWgs84(geometry) {
    if (!geometry) return null;
    if (geometry.type === 'GeometryCollection') {
      const geometries = (geometry.geometries || [])
        .map(inner => reprojectGeometryToWgs84(inner))
        .filter(Boolean);
      return geometries.length ? { type: 'GeometryCollection', geometries } : null;
    }
    if (!Array.isArray(geometry.coordinates)) {
      return null;
    }
    return {
      ...geometry,
      coordinates: transformCoordsToWgs84(geometry.coordinates)
    };
  }

  function reprojectFeatureToWgs84(feature) {
    if (!feature) return null;
    const geometry = reprojectGeometryToWgs84(feature.geometry);
    if (!geometry) return null;
    const clone = { type: 'Feature', geometry };
    if (feature.id !== undefined) {
      clone.id = feature.id;
    }
    if (feature.properties && typeof feature.properties === 'object') {
      clone.properties = { ...feature.properties };
    }
    return clone;
  }

  function buildDisplayFeatures(entry) {
    if (!entry) return [];
    const features = Array.isArray(entry.currentFeatures) ? entry.currentFeatures : [];
    if (!features.length) return [];
    const wgs = entry.isProjected ? features.map(reprojectFeatureToWgs84).filter(Boolean) : features;
    if (!entry.viewportClip || !state.map) return wgs;
    // Camadas com centenas de milhares de linhas: o Leaflet reprojeta tudo a cada zoom e trava.
    // Só entra no mapa o que cruza a tela (com folga); moveend refaz o recorte.
    const b = state.map.getBounds().pad(0.5);
    const w = b.getWest(), e = b.getEast(), s = b.getSouth(), n = b.getNorth();
    entry.displayFeatures = wgs.filter(f => {
      const bb = featureBBox(f);
      return bb && bb[0] <= e && bb[2] >= w && bb[1] <= n && bb[3] >= s;
    });
    return entry.displayFeatures;
  }

  const bboxCache = new WeakMap();
  function featureBBox(feature) {
    if (bboxCache.has(feature)) return bboxCache.get(feature);
    const bb = [Infinity, Infinity, -Infinity, -Infinity];
    (function walk(c) {
      if (typeof c[0] === 'number') {
        if (c[0] < bb[0]) bb[0] = c[0];
        if (c[1] < bb[1]) bb[1] = c[1];
        if (c[0] > bb[2]) bb[2] = c[0];
        if (c[1] > bb[3]) bb[3] = c[1];
      } else c.forEach(walk);
    })((feature.geometry && feature.geometry.coordinates) || []);
    const out = bb[0] === Infinity ? null : bb;
    bboxCache.set(feature, out);
    return out;
  }

  function planarRingArea(ring) {
    if (!Array.isArray(ring) || ring.length < 4) return 0;
    let sum = 0;
    for (let i = 1; i < ring.length; i += 1) {
      const [x1, y1] = ring[i - 1];
      const [x2, y2] = ring[i];
      sum += x1 * y2 - x2 * y1;
    }
    return Math.abs(sum) / 2;
  }

  function planarPolygonArea(coordinates) {
    if (!Array.isArray(coordinates)) return 0;
    return coordinates.reduce((total, ring, index) => {
      const area = planarRingArea(ring);
      return index === 0 ? total + area : total - area;
    }, 0);
  }

  function planarGeometryArea(geometry) {
    if (!geometry) return 0;
    const { type } = geometry;
    if (type === 'Polygon') {
      return planarPolygonArea(geometry.coordinates);
    }
    if (type === 'MultiPolygon') {
      return (geometry.coordinates || []).reduce((total, polygon) => total + planarPolygonArea(polygon), 0);
    }
    if (type === 'GeometryCollection') {
      return (geometry.geometries || []).reduce((total, inner) => total + planarGeometryArea(inner), 0);
    }
    return 0;
  }

  function planarLineLength(line) {
    if (!Array.isArray(line) || line.length < 2) return 0;
    let total = 0;
    for (let i = 1; i < line.length; i += 1) {
      const [x1, y1] = line[i - 1];
      const [x2, y2] = line[i];
      total += Math.hypot(x2 - x1, y2 - y1);
    }
    return total;
  }

  function planarGeometryLength(geometry) {
    if (!geometry) return 0;
    const { type } = geometry;
    if (type === 'LineString') {
      return planarLineLength(geometry.coordinates);
    }
    if (type === 'MultiLineString') {
      return (geometry.coordinates || []).reduce((total, line) => total + planarLineLength(line), 0);
    }
    if (type === 'GeometryCollection') {
      return (geometry.geometries || []).reduce((total, inner) => total + planarGeometryLength(inner), 0);
    }
    return 0;
  }

  function detectProjected(features) {
    if (!Array.isArray(features)) return false;
    return features.some(feature => geometryIsProjected(feature?.geometry));
  }

  function computeFeatureArea(feature, entry) {
    const geometry = feature?.geometry || null;
    if (!geometry) return 0;
    const usePlanar = entry?.isProjected ?? geometryIsProjected(geometry);
    if (usePlanar) {
      return planarGeometryArea(geometry);
    }
    try {
      return turf.area(feature);
    } catch (error) {
      console.warn('Falha ao calcular área com turf.area; retornando 0.', error);
      return 0;
    }
  }

  function computeFeatureLength(feature, entry) {
    const geometry = feature?.geometry || null;
    if (!geometry) return 0;
    const usePlanar = entry?.isProjected ?? geometryIsProjected(geometry);
    if (usePlanar) {
      return planarGeometryLength(geometry) / 1000;
    }
    try {
      return turf.length(feature, { units: 'kilometers' });
    } catch (error) {
      console.warn('Falha ao calcular comprimento com turf.length; retornando 0.', error);
      return 0;
    }
  }

  function getPointPreset(id) {
    const fallbackLabel = (id || '•').slice(0, 2).toUpperCase();
    return {
      fill: '#ef4444',
      stroke: '#7f1d1d',
      label: fallbackLabel,
      fontSize: 10,
      legendFontSize: 9,
      textColor: '#ffffff',
      ...POINT_LAYER_PRESETS[id]
    };
  }

  function buildPointSVG(preset, { size = 26, strokeWidth, fontSize } = {}) {
    const resolvedFontSize = fontSize ?? preset.fontSize ?? 10;
    const resolvedStroke = strokeWidth ?? 2;
    const label = escapeHtml(preset.label || '');
    const hasLabel = label.trim().length > 0;
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="${size}" height="${size}" aria-hidden="true">` +
      `<circle cx="12" cy="12" r="9" fill="${preset.fill}" stroke="${preset.stroke}" stroke-width="${resolvedStroke}" />` +
      (hasLabel
        ? `<text x="12" y="12" text-anchor="middle" dominant-baseline="middle" font-family="Inter, 'Segoe UI', sans-serif" font-size="${resolvedFontSize}" font-weight="700" fill="${preset.textColor || '#ffffff'}">${label}</text>`
        : '') +
      '</svg>';
  }

  function getPointIcon(entry, { size = 28 } = {}) {
    const key = `${entry.id}:${size}`;
    if (!pointIconCache.has(key)) {
      const preset = getPointPreset(entry.id);
      const svg = buildPointSVG(preset, { size });
      const icon = L.divIcon({
        className: `point-marker point-marker-${entry.id}`,
        html: svg,
        iconSize: [size, size],
        iconAnchor: [size / 2, size / 2],
        popupAnchor: [0, -(size / 2) + 4]
      });
      pointIconCache.set(key, icon);
    }
    return pointIconCache.get(key);
  }

  function getPointLegendSVG(entry) {
    const preset = getPointPreset(entry.id);
    const fontSize = preset.legendFontSize ?? Math.max((preset.fontSize || 10) - 1, 7);
    return buildPointSVG(preset, { size: 18, strokeWidth: 1.8, fontSize });
  }

  function getPointBillboard(entry, { size = 28 } = {}) {
    const key = `${entry.id}:${size}`;
    if (!pointBillboardCache.has(key)) {
      const preset = getPointPreset(entry.id);
      const svg = buildPointSVG(preset, { size });
      const url = `data:image/svg+xml;charset=UTF-8,${encodeURIComponent(svg)}`;
      pointBillboardCache.set(key, { url, size });
    }
    return pointBillboardCache.get(key);
  }

  const SOIL_COLORS = {
    'AFLORAMENTOS DE ROCHAS': '#593411',
    'ARGISSOLOS': '#bc7434',
    'CAMBISSOLOS': '#d89c63',
    'ESPELHOS DAGUA': '#4f9ed9',
    'ESPODOSSOLOS': '#6db5a6',
    'GLEISSOLOS': '#2b7da0',
    'LATOSSOLOS': '#f4d6a0',
    'NEOSSOLOS LITÓLICOS': '#8d5035',
    'NEOSSOLOS REGOLÍTICOS': '#c1784c',
    'NITOSSOLOS': '#f8b26a',
    'ORGANOSSOLOS': '#1f8b4d',
    'ÁREAS URBANAS': '#9f3a38'
  };

  const USO_COLORS = {
    'Agricultura Anual': '#f6d55c',
    'Agricultura Perene': '#ed9c44',
    'Área Construída': '#b13f3c',
    'Área Urbanizada': '#e34a33',
    "Corpos d'Água": '#4c78a8',
    "Corpos d'Água": '#4c78a8',
    'Floresta Nativa': '#1a7f3b',
    'Mangue': '#3b9d5d',
    'Pastagem/Campo': '#a3d47c',
    'Plantios Florestais': '#175c3c',
    'Solo Exposto/Mineração': '#f0b67f',
    'Várzea': '#7fc6bc'
  };
  const ENERGIA_COLORS = {
    'Transmissão': '#7c3aed',
    'Distribuição AT (LDAT)': '#d97706',
    'Alimentador 34,5 kV': '#eab308'
  };

  const DEGRADACAO_COLORS = {
    'DFRACA': '#fde68a', 'DMEDIA': '#f59e0b', 'DFORTE': '#b91c1c',
    'CIDADE': '#9ca3af', 'RIOS': '#3b82f6'
  };
  const DEGRADACAO_LABELS = {
    'DFRACA': 'Degradação fraca', 'DMEDIA': 'Degradação média',
    'DFORTE': 'Degradação forte', 'CIDADE': 'Área urbana', 'RIOS': 'Rios'
  };
  const APTIDAO_COLORS = {
    'Apto': '#2e7d4f', 'Restrito': '#e0a93e', 'Inapto': '#b6422e', '-': '#9ca3af'
  };
  const PLANTIOS_COLORS = {
    'Eucalyptus': '#4c9a2a', 'Pinus': '#175c3c', 'Corte raso ou recém-plantio': '#c2a878'
  };
  const UCS_COLORS = { 'Integral': '#1e6b46', 'Sustentável': '#7fb069' };
  const DENSIDADE_COLORS = {
    '< 10 hab/km²': '#fee5d9', '10 a 50': '#fcae91', '50 a 200': '#fb6a4a',
    '200 a 1.000': '#de2d26', '> 1.000 hab/km²': '#a50f15'
  };
  const TIPO_COLORS = { manancial: '#0e7fa6', alta_demanda: '#d97706' };
  const CAR_COLORS = { '0-4': '#c7e9c0', '4-10': '#74c476', '10-20': '#31a354', '20-50': '#006d2c', '>50': '#00441b' };
  const ESTRADA_COLORS = { rurais: '#d1495b', urbanas: '#6b7280' };
  const SOLOS_COLORS_PSH = Object.assign({}, SOIL_COLORS, { 'NEOSSOLOS QUARTZARÊNICOS': '#e8d9a8' });
  const linhaPopup = titulo => p => `<b>${titulo}</b><br>${Object.entries(p).filter(([k]) => k !== 'areas').map(([k, v]) => `${escapeHtml(k)}: ${escapeHtml(v)}`).join('<br>')}`;
  // 'manifest' = nome no data/manifest.json (padrão: id). Arquivos são preenchidos em init().
  const DATASET_CONFIG = [
    { id: 'bacias', name: 'Áreas prioritárias · bacias (31)', files: ['perimetros_bacias.geojson'], geom: 'polygon', defaultVisible: true,
      classField: 'tipo', palette: TIPO_COLORS, classLabels: { manancial: 'Bacia de manancial', alta_demanda: 'Bacia de alta demanda hídrica' },
      popup: p => `<b>${escapeHtml(p.nome)}</b><br>${p.tipo === 'manancial' ? 'Bacia de manancial' : 'Bacia de alta demanda hídrica'}<br>Área: ${fmtNum(p.area_ha)} ha<br>Municípios: ${escapeHtml(p.municipios)}<br><a href="ficha.html?area=${encodeURIComponent(p.slug)}">Abrir pré-diagnóstico →</a>` },
    { id: 'noroeste_136', semFiltro: true, name: 'Noroeste Expandido · proposta de 136 municípios', files: ['perimetro_noroeste_136.geojson'], geom: 'polygon' },
    { id: 'noroeste_116', semFiltro: true, name: 'Noroeste Expandido · 116 municípios', files: ['perimetro_noroeste_116.geojson'], geom: 'polygon' },
    { id: 'grandes_bacias', semFiltro: true, name: 'Grandes Bacias Prioritárias', files: ['perimetro_grandes_bacias.geojson'], geom: 'polygon' },
    { id: 'municipios_manancial', semFiltro: true, name: 'Municípios das bacias de manancial (32)', files: ['perimetro_municipios_manancial.geojson'], geom: 'polygon',
      popup: p => `<b>${escapeHtml(p.nome)}</b><br>Município com área em bacia de manancial do PSH<br><a href="regional.html?area=r-municipios-manancial">Painel regional →</a>` },
    { id: 'municipios_alta_demanda', semFiltro: true, name: 'Municípios das bacias de alta demanda (26)', files: ['perimetro_municipios_alta_demanda.geojson'], geom: 'polygon',
      popup: p => `<b>${escapeHtml(p.nome)}</b><br>Município com área em bacia de alta demanda hídrica do PSH<br><a href="regional.html?area=r-municipios-alta-demanda">Painel regional →</a>` },
    { id: 'municipios', name: 'Municípios (área no recorte)', files: ['municipios_contorno.geojson'], geom: 'polygon', metric: 'area', classField: 'NM_MUN', autoPalette: true, legendMax: 15, haField: 'ha_areas',
      visualHints: 'Mostra o município inteiro. A legenda soma a área de cada município dentro da área selecionada (bacia ou recorte regional); sem filtro, a área total do município.',
      popup: p => { let ha = null; try { ha = JSON.parse(p.ha_areas || '{}')[state.filter.area]; } catch (e) { /* sem área */ }
        return `<b>${escapeHtml(p.NM_MUN)}</b><br>Código IBGE ${escapeHtml(p.CD_MUN)}${ha != null ? `<br>${fmtNum(ha)} ha dentro da área selecionada` : ''}`; } },
    { id: 'regionais_idr', name: 'Regionais do IDR-Paraná', geom: 'polygon', classField: 'regional', autoPalette: true },
    { id: 'associacoes_municipios', name: 'Associações de municípios', geom: 'polygon' },
    { id: 'ottobacias_idr', name: 'Ottobacias (microbacias IDR)', geom: 'polygon', minZoom: 10 },
    { id: 'uso_solo', name: 'Uso do solo · IAT 2012-2016', geom: 'polygon', classField: 'NIVEL_II', palette: USO_COLORS, minZoom: 11 },
    { id: 'conflito_app', name: 'Uso antrópico em APP (30 m / 50 m nascentes)', geom: 'polygon', classField: 'NIVEL_II', palette: USO_COLORS },
    { id: 'declividade', name: 'Declividade (ALOS 12,5 m)', geom: 'polygon', classField: 'ClDec', palette: SLOPE_PALETTE, classLabels: SLOPE_LABELS, minZoom: 11 },
    { id: 'altimetria', name: 'Altimetria em faixas de 100 m (ALOS)', geom: 'polygon', classField: 'ClAlt', autoPalette: true, minZoom: 10 },
    { id: 'curvas', name: 'Curvas de nível 20 m (ALOS)', geom: 'line', metric: 'length', minZoom: 13, viewportClip: true },
    { id: 'solos', name: 'Solos (EMBRAPA/IAPAR, 1:250.000)', geom: 'polygon', classField: 'Cl_solos', palette: SOLOS_COLORS_PSH },
    { id: 'hidrografia', name: 'Hidrografia (rede otto IAT 2020)', geom: 'line', metric: 'length',
      popup: p => `<b>${escapeHtml(p.NomeRio || 'Curso d\'água')}</b><br>Ordem de Strahler: ${fmtNum(p.nustrahler)}<br>Área a montante: ${fmtNum(p.nuareamont)} km²<br>Dominialidade: ${escapeHtml(p.dedominial || '-')}` },
    { id: 'nascentes', name: 'Nascentes (derivadas da rede IAT)', geom: 'point', metric: 'count', canvasPoints: true, minZoom: 11 },
    { id: 'escoamento_fluxo', manifest: 'escoamento__fluxo', name: 'Escoamento: caminhos da enxurrada (modelo)', geom: 'line', metric: 'length', minZoom: 13, viewportClip: true,
      visualHints: 'Linha mais grossa onde drena mais área; partículas mostram o sentido. Calculado só pelo relevo (MDE ALOS 12,5 m a 30 m); não considera bueiros, terraços nem drenagem de estrada. É um modelo, não um laudo.',
      popup: p => `<b>Caminho da enxurrada</b><br>Área drenada a montante: ${fmtNum(p.area_contrib_ha)} ha<br>Ordem de Strahler: ${fmtNum(p.strahler)}<br><small>Modelo pelo relevo; não é laudo.</small>` },
    { id: 'escoamento_cruzamentos', manifest: 'escoamento__cruzamentos_estrada', name: 'Escoamento: estrada cortando enxurrada', geom: 'point', metric: 'count', canvasPoints: true,
      visualHints: 'Onde um caminho de enxurrada com mais de 5 ha a montante cruza uma estrada: candidato a ponto crítico de erosão. Conferir em campo.',
      popup: p => `<b>Estrada cortando enxurrada</b><br>Área drenada a montante: ${fmtNum(p.area_montante_ha)} ha<br>Declividade: ${fmtNum(p.declividade_pct)}%` },
    { id: 'escoamento_depressoes', manifest: 'escoamento__depressoes', name: 'Escoamento: depressões', geom: 'polygon', metric: 'area',
      popup: p => `<b>Depressão</b><br>Área: ${fmtNum(p.area_ha)} ha<br>Profundidade máxima: ${fmtNum(p.prof_max_m)} m` },
    { id: 'sisagua_captacoes', name: 'Captações de abastecimento público (SISAGUA)', geom: 'point', metric: 'count', classField: 'tipo_captacao', autoPalette: true,
      visualHints: 'Captações de sistemas públicos (SAA) cadastradas no SISAGUA/Vigiagua (Ministério da Saúde). Soluções individuais e coletivas não são mostradas (LGPD).',
      popup: p => `<b>${escapeHtml(p.manancial || 'Captação')}</b><br>${escapeHtml(p.tipo_captacao)} · ${escapeHtml(p.sistema)} (${escapeHtml(p.operador)})<br>Vazão captada: ${fmtNum(p.vazao_captada)} L/s<br>População do sistema: ${fmtNum(p.pop_abastecida_sistema)}<br>Outorga: ${escapeHtml(p.outorga || 'n.d.')}` },
    { id: 'esgoto_setores', name: 'Esgoto: fossa rudimentar por setor censitário (Censo 2022)', geom: 'polygon', classField: 'faixa_fossa_rudimentar',
      palette: { 'até 25%': '#fee5d9', '25 a 50%': '#fcae91', '50 a 75%': '#fb6a4a', 'mais de 75%': '#cb181d' },
      visualHints: 'Parcela dos domicílios do setor censitário com fossa rudimentar ou buraco (IBGE, Censo 2022). Valores do setor inteiro.',
      popup: p => `<b>Setor ${escapeHtml(p.CD_SETOR)}</b> (${escapeHtml(p.SITUACAO)}, ${escapeHtml(p.NM_MUN)})<br>Domicílios: ${fmtNum(p.domicilios)}<br>Rede geral: ${fmtNum(p.pct_rede)}% · fossa séptica: ${fmtNum(p.pct_fossa_septica)}%<br>Fossa rudimentar: ${fmtNum(p.pct_fossa_rudimentar)}% · vala, rio ou outra: ${fmtNum(p.pct_vala_rio_outra)}%${p.sigilo === 'Sim' ? '<br><small>Alguma categoria sob sigilo do IBGE.</small>' : ''}` },
    { id: 'licencas_bacias', manifest: 'licencas_ambientais', name: 'Licenças ambientais por grupo de atividade (IAT)', geom: 'point', metric: 'count', classField: 'grupo', autoPalette: true,
      visualHints: 'Licenças ambientais do IAT (SIA/SGA) nas 31 bacias, coloridas pelo grupo de atividade. Sem razão social nem protocolo.',
      popup: p => `<b>${escapeHtml(p.atividade || p.grupo || 'Licença ambiental')}</b><br>Grupo: ${escapeHtml(p.grupo || 'n.d.')}<br>${escapeHtml(p.modalidade || '')}<br>Emissão: ${escapeHtml(p.emissao || 'n.d.')} · validade: ${escapeHtml(p.validade || 'sem validade')}<br>Vigente: ${escapeHtml(p.vigente || 'n.d.')}<br>${escapeHtml(p.municipio || '')}` },
    { id: 'outorgas_bacias', manifest: 'outorgas_sigarh', name: 'Outorgas por tipo de interferência (SIGARH/IAT)', geom: 'point', metric: 'count', classField: 'tipo', autoPalette: true,
      visualHints: 'Outorgas e cadastros de uso de água do SIGARH (IAT) nas 31 bacias, coloridos pelo tipo de interferência. Sem requerente nem empreendimento.',
      popup: p => `<b>${escapeHtml(p.tipo || 'Outorga')}</b><br>Atividade: ${escapeHtml(p.finalidades || 'n.d.')}<br>${escapeHtml(p.documento || '')} ${escapeHtml(p.portaria || '')}<br>Situação: ${escapeHtml(p.situacao || 'n.d.')}${p.vencimento ? ` · vence em ${escapeHtml(p.vencimento)}` : ''}<br>Vazão máxima declarada: ${fmtNum(p.vazao_max_m3h)} m³/h<br>Corpo hídrico: ${escapeHtml([p.corpo_hidrico, p.nome_corpo_hidrico].filter(Boolean).join(' · ') || 'n.d.')}<br>${escapeHtml(p.municipio || '')}${p.cnae ? `<br>CNAE: ${escapeHtml(p.cnae)}` : ''}` },
    { id: 'assentamentos', name: 'Assentamentos (INCRA)', geom: 'polygon' },
    { id: 'terras_indigenas', name: 'Terras indígenas (FUNAI)', geom: 'polygon' },
    { id: 'quilombolas', name: 'Territórios quilombolas', geom: 'polygon' },
    { id: 'faxinais_territorios', name: 'Faxinais · territórios (IAT)', geom: 'polygon' },
    { id: 'faxinais', name: 'Faxinais · inventário 2010', geom: 'point', metric: 'count' },
    { id: 'ucs_estaduais', name: 'Unidades de conservação estaduais', geom: 'polygon', classField: 'grupo', autoPalette: true },
    { id: 'ucs_federais', name: 'Unidades de conservação federais', geom: 'polygon', classField: 'grupo', autoPalette: true },
    { id: 'pivos', name: 'Pivôs centrais de irrigação', geom: 'polygon' },
    { id: 'car', name: 'CAR · imóveis rurais ativos (SICAR)', geom: 'polygon', classField: 'clas_mod', palette: CAR_COLORS,
      classLabels: { '0-4': 'Até 4 módulos fiscais', '4-10': '4 a 10 MF', '10-20': '10 a 20 MF', '20-50': '20 a 50 MF', '>50': 'Mais de 50 MF' },
      visualHints: 'Base federal do CAR (SICAR/SFB), imóveis ativos. Dado autodeclaratório e público; não é cadastro fundiário.',
      popup: p => `<b>Imóvel do CAR</b><br>${escapeHtml(p.cod_imovel)}<br>${escapeHtml(p.municipio)} · ${escapeHtml(p.tipo_imovel)}<br>Área declarada: ${fmtNum(p.area_ha)} ha (${fmtNum(p.m_fiscal)} módulos fiscais)<br>Condição: ${escapeHtml(p.condicao)}<br>Inscrito em: ${escapeHtml(p.dat_criacao)}` },
    { id: 'estradas', name: 'Estradas (OSM)', geom: 'line', metric: 'length', classField: 'grupo', palette: ESTRADA_COLORS, minZoom: 10, viewportClip: true },
    { id: 'rodovias', name: 'Rodovias federais e estaduais', geom: 'line', metric: 'length', classField: 'esfera', autoPalette: true },
    { id: 'ferrovias', name: 'Ferrovias', geom: 'line', metric: 'length' },
    { id: 'distribuicao', name: 'Rede de distribuição MT (BDGD)', geom: 'line', metric: 'length', classField: 'grupo', autoPalette: true, minZoom: 11, viewportClip: true },
    { id: 'linhas_transmissao', name: 'Linhas de transmissão (EPE)', geom: 'line', metric: 'length' },
    { id: 'subestacoes', name: 'Subestações', geom: 'point', metric: 'count' },
    { id: 'usinas', name: 'Usinas de energia', geom: 'point', metric: 'count', classField: 'tipo', autoPalette: true },
    { id: 'gd_solar', name: 'Geração distribuída solar (ANEEL)', geom: 'point', metric: 'count', canvasPoints: true, minZoom: 12,
      visualHints: 'Só posição (arredondada pela ANEEL) e potência; sem titular.' },
    { id: 'armazens', name: 'Armazéns (CONAB)', geom: 'point', metric: 'count' },
    { id: 'ceasas', name: 'CEASAs', geom: 'point', metric: 'count' },
    { id: 'equipamentos_suas', name: 'CRAS, CREAS e segurança alimentar', geom: 'point', metric: 'count', classField: 'grupo', autoPalette: true },
    { id: 'adapar_unidades', name: 'Unidades da ADAPAR', geom: 'point', metric: 'count' },
    { id: 'rotas_turisticas', name: 'Rotas turísticas', geom: 'point', metric: 'count' },
    { id: 'conectividade_torres', name: 'Conectividade · torres (Anatel)', geom: 'point', metric: 'count', canvasPoints: true },
    { id: 'conectividade_sem_cobertura', name: 'Conectividade · áreas sem cobertura', geom: 'polygon' }
  ];

  const state = {
    selectedRegion,
    normalizedRegion,
    map: null,
    opacity: 0.7,
    layerStore: new Map(),
    orderedEntries: [],
    legendEl: null,
    hintsEl: null,
    allowedMunicipalities: new Set(),
    allowedMananciais: new Set(),
    regionMask: null,
    regionMask4326: null,
    regionBBox: null,
    regionBBox4326: null,
    filter: {
      region: selectedRegion,
      area: selectedRegion,
      municipality: '',
      manancial: ''
    }
  };

  const LAYER_STYLE_OVERRIDES = {
    municipios(style) {  // contorno colorido e preenchimento leve: a bacia continua visível por baixo
      return { ...style, color: style.fillColor || style.color, weight: 2.2, fillOpacity: 0.08 * state.opacity, opacity: 0.95 };
    },
    car(style, entry) {
      return {
        ...style,
        color: '#0f3d1f',
        weight: 1.4,
        // mantém a cor da classe (clas_mod); verde só como reserva sem classe
        fillColor: style.fillColor === '#1f78b4' ? '#2bb24c' : style.fillColor,
        fillOpacity: (entry.geom === 'polygon' ? 0.55 : style.fillOpacity || 0) * state.opacity,
        opacity: 0.95 * state.opacity
      };
    },
    uso_app(style, entry) {
      const baseFillOpacity = entry.geom === 'polygon' ? 0.6 : style.fillOpacity || 0;
      return {
        ...style,
        color: '#641919',
        weight: 0.8,
        // mantém a cor da classe de uso; vermelho só como reserva sem classe
        fillColor: style.fillColor === '#1f78b4' ? '#b91c1c' : style.fillColor,
        fillOpacity: baseFillOpacity * state.opacity,
        opacity: 0.85 * state.opacity
      };
    },
    hidrografia(style) {
      return {
        ...style,
        color: '#2b8cbe',
        weight: 2,
        opacity: 0.9 * state.opacity
      };
    },
    estradas(style) {
      return {
        ...style,
        color: '#d1495b',
        weight: 1.6,
        opacity: 0.85 * state.opacity
      };
    },
    escoamento_fluxo(style, entry, properties) {
      const area = Number((properties || {}).area_contrib_ha) || 1;
      const peso = Math.min(Math.max(0.4 + 1.1 * Math.log10(area), 0.4), 5);
      return { ...style, color: '#0e7fa6', weight: peso, opacity: 0.85 * state.opacity };
    },
    escoamento_cruzamentos(style) {
      return { ...style, radius: 5, weight: 1.5, color: '#7c2d12', fillColor: '#f97316', fillOpacity: state.opacity, opacity: state.opacity };
    },
    escoamento_depressoes(style) {
      return { ...style, color: '#1e40af', weight: 0.8, fillColor: '#60a5fa', fillOpacity: 0.45 * state.opacity, opacity: 0.8 * state.opacity };
    },
    perimetros(style) {
      return { ...style, color: '#7a3a24', weight: 1.2, fillColor: '#b3593a', fillOpacity: 0.45 * state.opacity, opacity: 0.9 * state.opacity };
    },
    soja(style) {
      return { ...style, color: '#a8891c', weight: 0.6, fillColor: '#d9b83c', fillOpacity: 0.55 * state.opacity, opacity: 0.8 * state.opacity };
    },
    assentamentos(style) {
      return { ...style, color: '#8a5a1e', weight: 1.4, fillColor: '#c98a3a', fillOpacity: 0.5 * state.opacity, opacity: 0.9 * state.opacity };
    },
    terras_indigenas(style) {
      return { ...style, color: '#7d4229', weight: 1.4, fillColor: '#b0603c', fillOpacity: 0.5 * state.opacity, opacity: 0.9 * state.opacity };
    },
    cnpj_agro(style, entry) {
      if (entry.geom === 'point') {
        return { ...style, radius: 4, weight: 1.2, color: '#8c3d1f', fillColor: '#d98f4a', fillOpacity: state.opacity, opacity: state.opacity };
      }
      return style;
    },
    rede_mt(style) {
      return { ...style, color: '#d97706', weight: 1.4, opacity: 0.85 * state.opacity };
    },
    rede_bt(style) {
      return { ...style, color: '#0891b2', weight: 1.1, opacity: 0.85 * state.opacity };
    },
    postes(style, entry) {
      if (entry.geom === 'point') {
        return { ...style, radius: 2.5, weight: 1, color: '#57330a', fillColor: '#a16207', fillOpacity: state.opacity, opacity: state.opacity };
      }
      return style;
    },
    transformadores(style, entry) {
      if (entry.geom === 'point') {
        return { ...style, radius: 4.5, weight: 1.4, color: '#7f1d1d', fillColor: '#dc2626', fillOpacity: state.opacity, opacity: state.opacity };
      }
      return style;
    },
    energia(style, entry, properties) {
      const tipo = `${(properties || {}).Tipo || ''}`.trim();
      const cor = ENERGIA_COLORS[tipo] || '#7c3aed';
      return {
        ...style,
        color: cor,
        weight: tipo === 'Transmissão' ? 2.4 : 1.8,
        dashArray: tipo === 'Transmissão' ? null : '6 4',
        opacity: 0.9 * state.opacity
      };
    }
  };

  document.title = `PSH Paraná · Mapa das áreas prioritárias${selectedRegion ? ' · ' + selectedRegion : ''}`;

  const regionPill = document.getElementById('regionPill');
  if (regionPill) {
    regionPill.textContent = selectedRegion;
  }

  function normalizeText(value) {
    return `${value ?? ''}`.trim().toLowerCase();
  }

  function getFilterFields(kind) {
    const fields = [];
    const canonical = FILTER_FIELDS[kind];
    if (canonical) fields.push(canonical);
    const aliases = FILTER_ALIASES[kind];
    if (Array.isArray(aliases)) {
      aliases.forEach(alias => {
        if (alias && !fields.includes(alias)) fields.push(alias);
      });
    }
    return fields;
  }

  function getFilterValue(properties, kind, { normalized = false } = {}) {
    if (!properties) return '';
    const candidates = getFilterFields(kind);
    for (const field of candidates) {
      if (!field) continue;
      if (Object.prototype.hasOwnProperty.call(properties, field)) {
        const raw = properties[field];
        if (raw !== undefined && raw !== null) {
          const text = `${raw}`.trim();
          if (text) {
            return normalized ? normalizeText(text) : text;
          }
        }
      }
    }
    return '';
  }

  async function fetchGeoJSON(url) {
    console.log('Carregando:', url);
    try {
      const response = await fetch(url);
      if (!response.ok) {
        console.error(`Erro HTTP ao carregar ${url}: ${response.status}`);
        throw new Error(`Erro ao carregar ${url}: ${response.status}`);
      }
      
      if (url.endsWith('.gz')) {
        const buffer = await response.arrayBuffer();
        console.log(`Arquivo .gz carregado: ${url}, tamanho: ${buffer.byteLength} bytes`);
        const text = pako.ungzip(new Uint8Array(buffer), { to: 'string' });
        const data = JSON.parse(text);
        console.log(`Dados descompactados de ${url}: ${data.features ? data.features.length : 0} features`);
        return data;
      }
      
      const data = await response.json();
      console.log(`Dados JSON de ${url}: ${data.features ? data.features.length : 0} features`);
      return data;
    } catch (error) {
      console.error(`Erro ao processar ${url}:`, error);
      throw error;
    }
  }

  async function loadGeoJSON(input) {
    const files = Array.isArray(input) ? input : [input];
    if (!files.length) {
      return { type: 'FeatureCollection', features: [] };
    }

    const collections = await Promise.all(
      files.map(async file => {
        const url = `data/${file}`;
        return fetchGeoJSON(url);
      })
    );

    if (collections.length === 1) {
      return collections[0];
    }

    const merged = { ...collections[0], features: [] };
    merged.features = collections.flatMap(fc => (Array.isArray(fc.features) ? fc.features : []));
    return merged;
  }

  function geometryTypeFromFeature(feature) {
    if (!feature) return null;
    const geometry = feature.geometry;
    if (!geometry) return null;
    if (geometry.type === 'GeometryCollection') {
      for (const inner of geometry.geometries || []) {
        const resolved = geometryTypeFromFeature({ geometry: inner });
        if (resolved) return resolved;
      }
      return null;
    }
    return geometry.type || null;
  }

  function inferGeometryKind(collection) {
    const features = collection?.features;
    if (!Array.isArray(features) || !features.length) {
      return 'polygon';
    }
    for (const feature of features) {
      const type = geometryTypeFromFeature(feature);
      if (!type) continue;
      if (type.includes('Polygon')) return 'polygon';
      if (type.includes('Line')) return 'line';
      if (type.includes('Point')) return 'point';
    }
    return 'polygon';
  }

  function metricFromGeometry(kind) {
    if (kind === 'line') return 'length';
    if (kind === 'point') return 'count';
    return 'area';
  }

  function hasFilterAttributes(feature) {
    if (!feature || !feature.properties) return false;
    return (
      getFilterValue(feature.properties, 'region') ||
      getFilterValue(feature.properties, 'municipality') ||
      getFilterValue(feature.properties, 'manancial')
    );
  }

  function normalizePalette(palette) {
    if (!palette) return null;
    const normalized = {};
    Object.entries(palette).forEach(([key, value]) => {
      if (!value) return;
      const trimmed = typeof key === 'string' ? key.trim() : key;
      normalized[trimmed] = value;
      if (typeof trimmed === 'string') {
        normalized[trimmed.toUpperCase()] = value;
      }
    });
    return normalized;
  }

  function normalizeClassLabels(labels) {
    if (!labels) return null;
    const normalized = {};
    Object.entries(labels).forEach(([key, value]) => {
      if (!key || !value) return;
      const trimmed = typeof key === 'string' ? key.trim() : key;
      normalized[trimmed] = value;
      if (typeof trimmed === 'string') {
        normalized[trimmed.toUpperCase()] = value;
      }
    });
    return normalized;
  }

  function buildAutoPalette(values) {
    const palette = {};
    values.forEach((value, index) => {
      const key = typeof value === 'string' ? value.trim() : value;
      const color = DEFAULT_CATEGORY_COLORS[index % DEFAULT_CATEGORY_COLORS.length];
      palette[key] = color;
      if (typeof key === 'string') {
        palette[key.toUpperCase()] = color;
      }
    });
    return palette;
  }

  function styleForEntry(entry, properties = {}) {
    const geom = entry.geom || 'polygon';
    const style = geom === 'line'
      ? { color: '#1f78b4', weight: 1.5, opacity: 0.8 * state.opacity }
      : geom === 'point'
        ? (() => {
            const preset = getPointPreset(entry.id);
            return {
              radius: 7,
              color: preset.stroke,
              weight: 2,
              fillColor: preset.fill,
              fillOpacity: state.opacity,
              opacity: state.opacity
            };
          })()
        : { color: '#1f78b4', weight: 1, fillColor: '#1f78b4', fillOpacity: 0.4 * state.opacity, opacity: 0.8 * state.opacity };

    if (entry.id === 'bacias' && geom === 'polygon') {
      style.color = '#1d4ed8';
      style.weight = 2.6;
      style.fillColor = '#bfdbfe';
      style.fillOpacity = 0.22 * state.opacity;
      style.opacity = 0.95;
    }

    if (entry.classField && entry.palette) {
      const raw = properties[entry.classField];
      if (raw !== undefined && raw !== null) {
        const key = typeof raw === 'string' ? raw.trim() : raw;
        const paletteColor = entry.palette[key] || (typeof key === 'string' ? entry.palette[key.toUpperCase()] : undefined);
        if (paletteColor) {
          if (geom === 'point') {
            style.fillColor = paletteColor;
            style.color = '#202020';
          } else {
            style.fillColor = paletteColor;
            style.color = entry.id === 'bacias' ? '#0f172a' : '#333333';
          }
        }
      }
    }

    const override = LAYER_STYLE_OVERRIDES[entry.id];
    if (typeof override === 'function') {
      return override(style, entry, properties);
    }

    return style;
  }

  function refreshLayerStyles() {
    state.orderedEntries.forEach(entry => {
      if (!entry.layer || !entry.loaded) return;
      if (entry.geom === 'point' && !entry.canvasPoints) {
        const icon = getPointIcon(entry);
        entry.layer.eachLayer(featureLayer => {
          if (!featureLayer) return;
          if (typeof featureLayer.setIcon === 'function') {
            featureLayer.setIcon(icon);
          }
          if (typeof featureLayer.setOpacity === 'function') {
            featureLayer.setOpacity(state.opacity);
          }
        });
        return;
      }
      entry.layer.eachLayer(featureLayer => {
        if (!featureLayer || !featureLayer.feature) return;
        const style = styleForEntry(entry, featureLayer.feature.properties || {});
        if (typeof featureLayer.setStyle === 'function') {
          featureLayer.setStyle(style);
        }
        if (typeof featureLayer.setRadius === 'function' && style.radius !== undefined) {
          featureLayer.setRadius(style.radius);
        }
      });
    });
  }

  function shouldRenderEntry(entry) {
    if (!entry || !entry.layer) return false;
    if (!state.map) return true;
    if (entry.minZoom !== undefined) {
      return state.map.getZoom() >= entry.minZoom;
    }
    return true;
  }

  function syncEntryLayer(entry, { force = false } = {}) {
    if (!entry || !entry.layer) return;
    const canRender = shouldRenderEntry(entry);
    if (!canRender) {
      if (entry.zoomVisible || force) {
        entry.layer.clearLayers();
        entry.zoomVisible = false;
      }
      return;
    }

    if (!entry.zoomVisible || force) {
      entry.layer.clearLayers();
      const displayFeatures = buildDisplayFeatures(entry);
      if (displayFeatures.length) {
        entry.layer.addData({ type: 'FeatureCollection', features: displayFeatures });
        if (entry.id === 'bacias' && state.map && state.map.hasLayer(entry.layer)) {
          entry.layer.bringToFront();
        }
      }
      entry.zoomVisible = true;
    }
  }

  function enforceZoomVisibility() {
    state.orderedEntries.forEach(entry => {
      if (!entry.loaded || entry.minZoom === undefined || entry.viewportClip) return;
      syncEntryLayer(entry);
    });
    refreshLayerStyles();
  }

  function formatNumber(value, digits = 2) {
    return new Intl.NumberFormat('pt-BR', {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits
    }).format(value);
  }

  function formatMetric(total, metric) {
    if (metric === 'area') {
      return `${formatNumber(total / 10000)} ha`;
    }
    if (metric === 'length') {
      return `${formatNumber(total)} km`;
    }
    return new Intl.NumberFormat('pt-BR').format(total);
  }

  function colorForClass(entry, value) {
    if (!entry || !entry.palette) return null;
    const key = typeof value === 'string' ? value.trim() : value;
    return entry.palette[key] || (typeof key === 'string' ? entry.palette[key.toUpperCase()] : null);
  }

  function labelForClass(entry, value) {
    if (!entry || !entry.classLabels) return value;
    const key = typeof value === 'string' ? value.trim() : value;
    return (
      entry.classLabels[key] ||
      (typeof key === 'string' ? entry.classLabels[key.toUpperCase()] : undefined) ||
      value
    );
  }

  function aggregateMetrics(entry, features) {
    let total = 0;
    const breakdown = new Map();

    features.forEach(feature => {
      let value = 0;
      try {
        if (entry.haField && state.filter.area) {  // área já calculada no pipeline para cada recorte (ex.: município dentro da bacia)
          value = (Number(JSON.parse(feature.properties?.[entry.haField] || '{}')[state.filter.area]) || 0) * 1e4;  // ha -> m² (formatMetric espera m²)
        } else if (entry.metric === 'area') {
          value = computeFeatureArea(feature, entry);
        } else if (entry.metric === 'length') {
          value = computeFeatureLength(feature, entry);
        } else {
          value = 1;
        }
      } catch (error) {
        console.error('Erro ao calcular métrica da legenda', error);
        value = 0;
      }

      if (!Number.isFinite(value)) {
        value = 0;
      }

      total += value;

      if (entry.classField) {
        const rawClass = feature.properties?.[entry.classField];
        const hasValue = rawClass !== undefined && rawClass !== null && `${rawClass}`.trim() !== '';
        const classKey = hasValue ? `${rawClass}`.trim() : 'Sem classificação';
        const previous = breakdown.get(classKey) || 0;
        breakdown.set(classKey, previous + value);
      }
    });

    return { total, breakdown };
  }

  function updateLegend() {
    if (!state.legendEl || !state.map) return;
    const rows = [];
    state.orderedEntries.forEach(entry => {
      const layer = entry.layer;
      if (!layer || !entry.loaded || !state.map.hasLayer(layer)) return;

      const block = ['<div class="legend-block">'];


      const features = entry.currentFeatures || [];

      if (!shouldRenderEntry(entry)) {
        block.push(`<h4>${entry.name}</h4>`);
        if (entry.minZoom !== undefined) {
          block.push(`<div class="legend-note">Aproxime o mapa (zoom ≥ ${entry.minZoom}) para visualizar os dados.</div>`);
        }
        block.push('</div>');
        rows.push(block.join(''));
        return;
      }

      if (!features.length) {
        block.push(`<h4>${entry.name}</h4>`);
        block.push('<div class="legend-note">Sem registros para o filtro aplicado.</div>');
        block.push('</div>');
        rows.push(block.join(''));
        return;
      }

      const { total, breakdown } = aggregateMetrics(entry, features);
      block.push(`<div class="legend-header"><h4>${entry.name}</h4><span class="legend-total">Total: ${formatMetric(total, entry.metric)}</span></div>`);

      if (breakdown.size) {
        let items = Array.from(breakdown.entries()).sort((a, b) => b[1] - a[1]);
        if (entry.legendMax && items.length > entry.legendMax) {  // recortes regionais: os maiores e o resto somado
          const resto = items.slice(entry.legendMax);
          items = [...items.slice(0, entry.legendMax), [`Outros ${resto.length}`, resto.reduce((s, [, v]) => s + v, 0)]];
        }
        block.push('<ul class="legend-list">');
        items.forEach(([className, value]) => {
          if (value === 0) return;
          const color = colorForClass(entry, className) || '#d1d5db';
          const swatchClass = entry.geom === 'line'
            ? 'legend-swatch line'
            : entry.geom === 'point'
              ? 'legend-swatch point'
              : 'legend-swatch';
          const styleAttr = color && entry.geom !== 'point'
            ? entry.geom === 'line'
              ? `style="background:${color}; border-color:${color};"`
              : `style="background:${color};"`
            : '';
          const swatchContent = entry.geom === 'point' ? getPointLegendSVG(entry) : '';
          const label = labelForClass(entry, className);
          block.push(`<li class="legend-item"><span class="${swatchClass}" ${styleAttr}>${swatchContent}</span><span class="legend-label">${label}</span><span class="legend-value">${formatMetric(value, entry.metric)}</span></li>`);
        });
        block.push('</ul>');
      } else if (entry.geom === 'point') {
        block.push('<ul class="legend-list">');
        block.push(`<li class="legend-item"><span class="legend-swatch point">${getPointLegendSVG(entry)}</span><span class="legend-label">Registros</span><span class="legend-value">${formatMetric(total, entry.metric)}</span></li>`);
        block.push('</ul>');
      }

      block.push('</div>');
      rows.push(block.join(''));
    });
    state.legendEl.innerHTML = rows.join('') || '<div class="legend-empty">Nenhuma camada ativa</div>';
    updateLayerHints();
  }

  function updateLayerHints() {
    if (!state.hintsEl) return;
    const rows = [];
    state.orderedEntries.forEach(entry => {
      const layer = entry.layer;
      if (!layer || !entry.loaded || !state.map || !state.map.hasLayer(layer)) return;
      const notes = [];
      if (!shouldRenderEntry(entry) && entry.minZoom !== undefined) {
        notes.push(`Aproxime o mapa (zoom ≥ ${entry.minZoom}) para renderizar os dados.`);
      }
      if (entry.visualHints) {
        notes.push(entry.visualHints);
      }
      if (notes.length) {
        rows.push(`<div><b>${entry.name}</b><ul>${notes.map(note => `<li>${note}</li>`).join('')}</ul></div>`);
      }
    });


    state.hintsEl.innerHTML = rows.length ? `<h4>Dicas de visualização</h4>${rows.join('')}` : '';
  }

  function featureAreas(properties) {
    const raw = properties && (properties.areas ?? properties.slug);
    return raw ? `${raw}`.split(';').map(x => x.trim()) : null;
  }

  // Bacias aninhadas (ex.: Rio Verde contém Alívio): o relevo de cada rodada se sobrepõe.
  // Sem filtro ou com recorte regional, cada face mostra só a rodada da bacia mais externa.
  function origemExterna(properties, areas) {
    const idx = state.areasIdx || {};
    const bacias = areas.filter(s => !s.startsWith('r-'));
    const externas = bacias.filter(s => !((idx[s] || {}).contida_em || []).some(c => bacias.includes(c)));
    return externas.includes(properties.origem);
  }

  function passesFilter(properties) {
    if (!state.filter.area) {
      const areas = featureAreas(properties);
      return properties && properties.origem && areas ? origemExterna(properties, areas) : true;
    }
    const areas = featureAreas(properties);
    if (!areas) return true;              // camada sem rótulo de área (contexto) fica visível
    if (properties.origem && !state.filter.area.startsWith('r-')) return properties.origem === state.filter.area;
    if (properties.origem) return origemExterna(properties, areas);
    return areas.includes(state.filter.area);
  }

  function fitMapToFeatures(features, { isProjected = false } = {}) {
    if (!state.map || !Array.isArray(features) || !features.length) return;
    const normalizedFeatures = isProjected
      ? features.map(reprojectFeatureToWgs84).filter(Boolean)
      : features;
    if (!normalizedFeatures.length) return;
    try {
      const bbox = turf.bbox({ type: 'FeatureCollection', features: normalizedFeatures });
      const bounds = L.latLngBounds(
        [bbox[1], bbox[0]],
        [bbox[3], bbox[2]]
      );
      if (bounds.isValid()) {
        state.map.fitBounds(bounds, { padding: [24, 24] });
      }
    } catch (error) {
      console.error('Erro ao ajustar o zoom para o filtro', error);
    }
  }

  function fitToFilteredSelection() {
    const baciasEntry = state.layerStore.get('bacias');
    if (!baciasEntry || !baciasEntry.currentFeatures?.length) return;
    fitMapToFeatures(baciasEntry.currentFeatures, { isProjected: baciasEntry.isProjected });
  }

  function collectFilterUniverse() {
    const allowedMunicipalities = new Set();
    const allowedMananciais = new Set();
    const baciasEntry = state.layerStore.get('bacias');
    if (baciasEntry && Array.isArray(baciasEntry.originalFeatures)) {
      baciasEntry.originalFeatures.forEach(feature => {
        const props = feature?.properties;
        const municipality = getFilterValue(props, 'municipality');
        if (municipality) {
          allowedMunicipalities.add(normalizeText(municipality));
        }
        const manancial = getFilterValue(props, 'manancial');
        if (manancial) {
          allowedMananciais.add(normalizeText(manancial));
        }
      });
    }
    state.allowedMunicipalities = allowedMunicipalities;
    state.allowedMananciais = allowedMananciais;
    updateRegionMask();
  }

  function updateRegionMask() {
    const baciasEntry = state.layerStore.get('bacias');
    if (!baciasEntry || !Array.isArray(baciasEntry.originalFeatures)) {
      state.regionMask = null;
      state.regionMask4326 = null;
      state.regionBBox = null;
      state.regionBBox4326 = null;
      return;
    }

    const features = baciasEntry.originalFeatures
      .filter(feature => feature && feature.geometry)
      .map(feature => ({ type: 'Feature', geometry: feature.geometry }));

    if (!features.length) {
      state.regionMask = null;
      state.regionMask4326 = null;
      state.regionBBox = null;
      state.regionBBox4326 = null;
      return;
    }

    state.regionMask = features;
    state.regionMask4326 = features;
    state.regionBBox = null;
    state.regionBBox4326 = null;
    try {
      state.regionBBox = turf.bbox({ type: 'FeatureCollection', features });
    } catch (error) {
      console.warn('Não foi possível calcular a extensão da regional selecionada.', error);
      state.regionBBox = null;
    }

    const maskIsProjected = features.some(feature => geometryIsProjected(feature.geometry));
    if (maskIsProjected) {
      const geographicFeatures = features
        .map(reprojectFeatureToWgs84)
        .filter(Boolean);
      if (geographicFeatures.length) {
        state.regionMask4326 = geographicFeatures;
        try {
          state.regionBBox4326 = turf.bbox({ type: 'FeatureCollection', features: geographicFeatures });
        } catch (error) {
          console.warn('Não foi possível calcular a extensão em coordenadas geográficas.', error);
          state.regionBBox4326 = null;
        }
      } else {
        state.regionMask4326 = null;
        state.regionBBox4326 = null;
      }
    } else {
      state.regionBBox4326 = state.regionBBox;
    }

    if (!state.regionBBox4326 && state.regionMask4326) {
      try {
        state.regionBBox4326 = turf.bbox({ type: 'FeatureCollection', features: state.regionMask4326 });
      } catch (error) {
        console.warn('Não foi possível calcular a extensão geográfica da regional.', error);
        state.regionBBox4326 = null;
      }
    }
  }

  async function ensureRegionMask() {
    if (!state.normalizedRegion) return null;
    if (state.regionMask) return state.regionMask;
    const baciasEntry = state.layerStore.get('bacias');
    if (!baciasEntry) return null;
    if (!baciasEntry.loaded) {
      await baciasEntry.ensureLoaded();
    }
    updateRegionMask();
    return state.regionMask;
  }

  function getRegionMaskContext({ isProjected = false } = {}) {
    const mask = isProjected ? state.regionMask : state.regionMask4326 || state.regionMask;
    const bbox = isProjected ? state.regionBBox : state.regionBBox4326 || state.regionBBox;
    return { mask, bbox };
  }

  function bboxIntersectsRegion(feature, bbox) {
    if (!bbox) return true;
    try {
      const featureBBox = turf.bbox(feature);
      const [minX, minY, maxX, maxY] = bbox;
      return !(
        featureBBox[2] < minX ||
        featureBBox[0] > maxX ||
        featureBBox[3] < minY ||
        featureBBox[1] > maxY
      );
    } catch (error) {
      return true;
    }
  }

  function filterByRegionMask(features) {
    return Array.isArray(features) ? features : [];
  }

  function applyFilter({ fit = false } = {}) {
    state.orderedEntries.forEach(entry => {
      if (!entry.loaded) return;
      if (!entry.filterable) {
        entry.currentFeatures = filterByRegionMask(entry.originalFeatures, { isProjected: entry.isProjected });
        syncEntryLayer(entry, { force: true });
        return;
      }
      const filtered = filterByRegionMask(
        entry.originalFeatures.filter(feature => passesFilter(feature.properties)),
        { isProjected: entry.isProjected }
      );
      entry.currentFeatures = filtered;
      syncEntryLayer(entry, { force: true });
    });
    refreshLayerStyles();
    updateLegend();
    if (state.animEscoamento) state.animEscoamento.refresh();  // partículas seguem o filtro novo
    if (is3DMode && cesiumViewer) {
      setTimeout(() => syncLayersToCesium(), 100);
    }

    if (fit) {
      fitToFilteredSelection();
    }
  }

  function populateSelect(selectEl, values, placeholder) {
    if (!selectEl) return;
    selectEl.innerHTML = '';
    const firstOption = document.createElement('option');
    firstOption.value = '';
    firstOption.textContent = placeholder;
    selectEl.appendChild(firstOption);
    values.forEach(value => {
      const option = document.createElement('option');
      option.value = value;
      option.textContent = value;
      selectEl.appendChild(option);
    });
  }

  async function setupFilters() {
    if (!state.map) return;
    const areas = await fetch('data/areas_index.json').then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
      .catch(() => { avisoFalha('lista de áreas (data/areas_index.json)'); return []; });
    state.areasIdx = Object.fromEntries(areas.map(a => [a.slug, a]));
    const control = L.control({ position: 'topleft' });
    control.onAdd = () => {
      const container = L.DomUtil.create('div', 'leaflet-control micro-filter');
      const grupos = { manancial: 'Bacias de manancial', alta_demanda: 'Bacias de alta demanda hídrica', regional: 'Recortes regionais' };
      const opts = Object.entries(grupos).map(([tipo, rotulo]) => {
        const itens = areas.filter(a => a.tipo === tipo)
          .map(a => `<option value="${escapeHtml(a.slug)}">${escapeHtml(a.nome)}</option>`).join('');
        return itens ? `<optgroup label="${rotulo}">${itens}</optgroup>` : '';
      }).join('');
      container.innerHTML = `
        <h4>Área prioritária</h4>
        <select id="fArea" aria-label="Filtrar por área prioritária"><option value="">— Todas as áreas —</option>${opts}</select>
        <a id="fFicha" class="btn link-btn" href="#" style="display:none;margin-top:6px">Pré-diagnóstico →</a>
        <button id="fClear" type="button">Limpar filtro</button>
      `;
      L.DomEvent.disableClickPropagation(container);
      L.DomEvent.disableScrollPropagation(container);
      return container;
    };
    control.addTo(state.map);
    const sel = document.getElementById('fArea');
    const ficha = document.getElementById('fFicha');
    const aplicar = slug => {
      state.filter.area = slug;
      sel.value = slug;
      const a = areas.find(x => x.slug === slug);
      ficha.style.display = a && a.tipo !== 'regional' ? '' : 'none';
      if (a) ficha.href = `ficha.html?area=${encodeURIComponent(slug)}`;
      const url = new URL(window.location.href);
      if (slug) url.searchParams.set('area', slug); else url.searchParams.delete('area');
      window.history.replaceState(null, '', url.toString());
      applyFilter();
      if (a && a.bbox) state.map.fitBounds([[a.bbox[1], a.bbox[0]], [a.bbox[3], a.bbox[2]]], { padding: [24, 24] });
      else state.map.setView([-24.3, -52.2], 7);
    };
    sel.addEventListener('change', e => aplicar((e.target.value || '').trim()));
    document.getElementById('fClear').addEventListener('click', () => aplicar(''));
    if (state.filter.area) aplicar(state.filter.area);
  }

  function computeVisibleBounds() {
    let bounds = null;
    state.orderedEntries.forEach(entry => {
      const layer = entry.layer;
      if (!layer || !entry.loaded || !state.map.hasLayer(layer)) return;
      const layerBounds = layer.getBounds?.();
      if (!layerBounds || !layerBounds.isValid()) return;
      if (!bounds) {
        bounds = layerBounds.clone();
      } else {
        bounds.extend(layerBounds);
      }
    });
    return bounds;
  }

  function setupFitControl() {
    const button = document.getElementById('fitAll');
    if (!button) return;
    button.addEventListener('click', () => {
      if (!state.map) return;
      const bounds = computeVisibleBounds();
      if (bounds && bounds.isValid()) {
        state.map.fitBounds(bounds, { padding: [24, 24] });
      } else {
        fitToFilteredSelection();
      }
    });
  }

  function setupOpacityControl() {
    const slider = document.getElementById('opacity');
    const label = document.getElementById('opacityVal');
    if (!slider) return;

    const update = () => {
      const raw = Number(slider.value);
      const percent = Number.isFinite(raw) ? Math.min(Math.max(raw, 0), 100) : 70;
      state.opacity = percent / 100;
      if (label) label.textContent = `${percent}%`;
      refreshLayerStyles();
      if (is3DMode && cesiumViewer) { syncLayersToCesium(); }
    };

    slider.addEventListener('input', update);
    update();
  }

  function fmtNum(v) {
    if (v === null || v === undefined || v === '') return '-';
    const n = Number(v);
    return Number.isFinite(n) ? n.toLocaleString('pt-BR', { maximumFractionDigits: 1 }) : '-';
  }

  function onEachFeature(feature, layer) {
    const properties = feature.properties || {};
    const html = Object.entries(properties)
      .filter(([, value]) => value != null && value !== '')
      .map(([key, value]) => `<div><b>${escapeHtml(key)}</b>: ${escapeHtml(value)}</div>`)
      .join('');
    if (html) {
      layer.bindPopup(html);
    }
  }

  function createEntry(config) {
    const entry = {
      id: config.id,
      name: config.name,
      files: config.files,
      geom: config.geom || 'polygon',
      metric: config.metric || 'area',
      classField: config.classField,
      palette: normalizePalette(config.palette),
      classLabels: normalizeClassLabels(config.classLabels),
      autoPalette: config.autoPalette,
      haField: config.haField,
      legendMax: config.legendMax,
      visualHints: config.visualHints || '',
      minZoom: Number.isFinite(config.minZoom) ? Number(config.minZoom) : undefined,
      canvasPoints: !!config.canvasPoints,
      viewportClip: !!config.viewportClip,
      filterable: false,
      originalFeatures: [],
      currentFeatures: [],
      layer: null,
      loaded: false,
      loadingPromise: null,
      ensureLoaded: null,
      zoomVisible: true,
      isProjected: false
    };

    const layer = L.geoJSON(null, {
      style: feature => styleForEntry(entry, feature.properties || {}),
      pointToLayer: (feature, latlng) => {
        if (entry.geom === 'point' && !entry.canvasPoints) {
          return L.marker(latlng, { icon: getPointIcon(entry) });
        }
        return L.circleMarker(latlng, styleForEntry(entry, feature.properties || {}));
      },
      onEachFeature: config.popup
        ? (feature, lyr) => lyr.bindPopup(config.popup(feature.properties || {}))
        : onEachFeature
    });

    entry.layer = layer;

    entry.ensureLoaded = async () => {
      if (entry.loaded) return;
      if (entry.loadingPromise) return entry.loadingPromise;

      entry.loadingPromise = (async () => {
        const fc = await loadGeoJSON(config.files);
        const geom = config.geom || inferGeometryKind(fc);
        entry.geom = geom;
        entry.metric = config.metric || metricFromGeometry(geom);
        const allFeatures = Array.isArray(fc.features) ? fc.features : [];
        entry.filterable = !config.semFiltro && allFeatures.some(f => f && f.properties && (f.properties.areas || f.properties.slug));
        const datasetIsProjected = detectProjected(allFeatures);
        entry.isProjected = datasetIsProjected;
        const features = allFeatures;

        if (entry.classField) {
          const categories = Array.from(new Set(
            features
              .map(feature => feature.properties?.[entry.classField])
              .filter(value => value !== undefined && value !== null && `${value}`.trim() !== '')
              .map(value => `${value}`.trim())
          ));
          if (!entry.palette && (entry.autoPalette || categories.length)) {
            entry.palette = buildAutoPalette(categories);
          }
        }

        entry.originalFeatures = features;
        entry.currentFeatures = features;
        entry.isProjected = detectProjected(features);
        syncEntryLayer(entry, { force: true });
        entry.loaded = true;
      })().catch(error => {
        console.error(`Erro ao carregar a camada "${config.name}"`, error);
      }).finally(() => {
        entry.loadingPromise = null;
      });

      return entry.loadingPromise;
    };

    state.layerStore.set(entry.id, entry);
    state.orderedEntries.push(entry);
    return entry;
  }

  async function ensureLayerLoaded(entry) {
    await entry.ensureLoaded();
    if (entry.filterable) {
      applyFilter();
    } else {
      updateLegend();
    }
  }

  // Camadas do GeoPR (IAT) desenhadas ao vivo pelo serviço ArcGIS 'export' (não recortadas)
  const GEOPR_LIVE = {
    'Outorgas SIGARH': 'outorgas_sigarh',
    'Licenciamento ambiental': 'licencas_ambientais_sia_sga',
    'Nascentes (FBDS)': 'fbds_nascentes',
    'Solos (EMBRAPA)': 'solos_parana_embrapa',
    'Litologia': 'litologia_pr',
    'Geomorfologia (ZEE-PR)': 'zee_unidades_geomorfologicas',
    'Curvas de nível 1:50.000': 'curvas_de_nivel_1_50000_20m'
  };
  function geoprLayer(servico) {
    const Export = L.TileLayer.extend({
      getTileUrl(c) {
        const size = 256, z = c.z;
        const nw = this._map.options.crs.project(this._map.unproject([c.x * size, c.y * size], z));
        const se = this._map.options.crs.project(this._map.unproject([(c.x + 1) * size, (c.y + 1) * size], z));
        const bbox = [nw.x, se.y, se.x, nw.y].join(',');
        return `https://geopr.iat.pr.gov.br/server/rest/services/00_PUBLICACOES/${servico}/MapServer/export?bbox=${bbox}&bboxSR=3857&imageSR=3857&size=256,256&format=png32&transparent=true&dpi=96&f=image`;
      }
    });
    return new Export('', { opacity: 0.85, attribution: 'GeoPR / IAT', maxZoom: 19, zIndex: 450 });
  }

  function avisoFalha(oque) {
    const d = document.createElement('div');
    d.setAttribute('role', 'alert');
    d.style.cssText = 'position:fixed;top:64px;left:50%;transform:translateX(-50%);z-index:9999;background:#fff7ed;border:1px solid #d97706;padding:8px 14px;border-radius:8px;font:14px system-ui';
    d.textContent = `Não foi possível carregar: ${oque}. Recarregue a página.`;
    document.body.appendChild(d);
  }

  async function init() {
    console.log('Iniciando mapa com região:', selectedRegion);
    
    // Adicionar tratamento de erro para toda a inicialização
    try {
      const baseLayers = {
      'OpenStreetMap': L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> colaboradores',
        maxZoom: 19
      }),
      'ESRI Satélite': L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
        attribution: 'Tiles &copy; Esri &mdash; Source: Esri, Maxar, Earthstar Geographics',
        maxZoom: 19
      }),
      'ESRI Topográfico': L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}', {
        attribution: 'Tiles &copy; Esri &mdash; Source: Esri, HERE, Garmin, USGS, NGA',
        maxZoom: 19
      }),
      'ESRI Claro': L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}', {
        attribution: 'Tiles &copy; Esri &mdash; Esri, DeLorme, NAVTEQ',
        maxZoom: 19,
        maxNativeZoom: 16
      })
    };

      // Verificar se o elemento do mapa existe
      const mapElement = document.getElementById('map');
      if (!mapElement) {
        throw new Error('Elemento #map não encontrado no DOM');
      }
      
      state.map = L.map('map', {
        center: [-24.5, -51],
        zoom: 7,
        preferCanvas: true,
        layers: [baseLayers['OpenStreetMap']]
      });
      
      console.log('Mapa criado com sucesso');

    const overlays = {};
    const defaultLoads = [];
    const manifest = await fetch('data/manifest.json').then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
      .catch(() => { avisoFalha('catálogo de camadas (data/manifest.json)'); return {}; });
    const configs = DATASET_CONFIG.filter(config => {
      if (config.files) return true;
      const m = manifest[config.manifest || config.id];
      if (!m || !m.files || !m.files.length) return false;
      config.files = m.files;
      config.fonte = m.fonte;
      if (m.fonte && !config.visualHints) config.visualHints = `Fonte: ${m.fonte}.`;
      return true;
    });

    configs.forEach(config => {
      const entry = createEntry(config);
      overlays[entry.name] = entry.layer;
      if (config.defaultVisible) {
        entry.layer.addTo(state.map);
        defaultLoads.push(entry.ensureLoaded().then(() => {
          if (entry.filterable) {
            applyFilter();
          }
        }));
      }
    });

    Object.entries(GEOPR_LIVE).forEach(([nome, servico]) => {
      overlays[`GeoPR ao vivo · ${nome}`] = geoprLayer(servico);
    });
    L.control.layers(baseLayers, overlays, { collapsed: true }).addTo(state.map);

    const fluxoEntry = state.layerStore.get('escoamento_fluxo');
    const animEscoamento = (fluxoEntry && window.criarAnimacaoEscoamento)
      ? window.criarAnimacaoEscoamento(state.map, () => fluxoEntry.displayFeatures || [])
      : null;
    state.animEscoamento = animEscoamento;
    state.map.on('overlayremove', event => {
      if (animEscoamento && fluxoEntry && event.layer === fluxoEntry.layer) animEscoamento.stop();
    });

    state.map.on('overlayadd', event => {
      const entry = state.orderedEntries.find(candidate => candidate.layer === event.layer);
      if (!entry) return;
      ensureLayerLoaded(entry).then(() => {
        if (animEscoamento && entry === fluxoEntry && state.map.hasLayer(entry.layer)) animEscoamento.start();
      }).catch(error => console.error(error));
      if (is3DMode && cesiumViewer) {
        setTimeout(() => syncLayersToCesium(), 100);
      }
    });

    state.map.on('zoomend', () => {
      enforceZoomVisibility();
      updateLegend();
    });

    // Recorte por tela (viewportClip): refaz no fim de cada pan/zoom.
    state.map.on('moveend', () => {
      const clipped = state.orderedEntries.filter(entry => entry.loaded && entry.viewportClip);
      if (!clipped.length) return;
      clipped.forEach(entry => syncEntryLayer(entry, { force: shouldRenderEntry(entry) }));
      refreshLayerStyles();
    });

    state.map.on('overlayremove', event => {
      updateLegend();
      if (is3DMode && cesiumViewer) {
        const entry = state.orderedEntries.find(candidate => candidate.layer === event.layer);
        if (entry && cesiumDataSources.has(entry.id)) {
          const dataSource = cesiumDataSources.get(entry.id);
          cesiumViewer.dataSources.remove(dataSource);
          cesiumDataSources.delete(entry.id);
        }
      }
    });

    await Promise.all(defaultLoads);

    await setupFilters();
    applyFilter();
    const alvo = /^#(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)$/.exec(window.location.hash);  // ficha.html → map.html?area=…#lat,lon
    if (alvo) {
      const ll = [Number(alvo[1]), Number(alvo[2])];
      state.map.setView(ll, 16);
      L.circleMarker(ll, { radius: 10, color: '#7c2d12', weight: 3, fill: false }).addTo(state.map);
    }
    setupFitControl();
    setupOpacityControl();
    setup3DToggle();
    setupTerrainExaggeration();

    const legendControl = L.control({ position: 'bottomright' });
    legendControl.onAdd = () => {
      state.legendEl = L.DomUtil.create('div', 'legend-dock');
      return state.legendEl;
    };
    legendControl.addTo(state.map);

    const hintsControl = L.control({ position: 'bottomleft' });
    hintsControl.onAdd = () => {
      state.hintsEl = L.DomUtil.create('div', 'layer-hints');
      return state.hintsEl;
    };
    hintsControl.addTo(state.map);

      enforceZoomVisibility();
      updateLegend();
      
      console.log('Inicialização completa');
    } catch (error) {
      console.error('Erro crítico na inicialização do mapa:', error);
      // Mostrar erro na interface
      const mapElement = document.getElementById('map');
      if (mapElement) {
        mapElement.innerHTML = `
          <div style="padding: 20px; text-align: center; margin-top: 100px;">
            <h2>Erro ao carregar o mapa</h2>
            <p>${error.message}</p>
            <p>Por favor, recarregue a página ou verifique o console para mais detalhes.</p>
          </div>
        `;
      }
    }
  }

  // ========================================
  // CESIUM 3D VIEWER INTEGRATION
  // ========================================

  let cesiumViewer = null;
  let is3DMode = false;
  let cesiumDataSources = new Map();
  let leafletControlContainer = null;
  let leafletControlHost = null;
  let leafletControlHome = null;

  function ensureControlHost() {
    if (!state.map || (leafletControlHost && leafletControlContainer)) return;

    const mapEl = state.map.getContainer();
    const container = mapEl?.querySelector('.leaflet-control-container');
    if (!container) return;

    leafletControlContainer = container;
    leafletControlHome = mapEl;
    leafletControlHost = document.querySelector('.leaflet-control-host');

    if (!leafletControlHost) {
      leafletControlHost = document.createElement('div');
      leafletControlHost.className = 'leaflet-control-host';
      document.body.appendChild(leafletControlHost);
    }
  }

  function moveControlsToHost() {
    ensureControlHost();
    if (leafletControlContainer && leafletControlHost && leafletControlContainer.parentElement !== leafletControlHost) {
      leafletControlHost.appendChild(leafletControlContainer);
    }
  }

  function moveControlsToMap() {
    if (leafletControlContainer && leafletControlHome && leafletControlContainer.parentElement !== leafletControlHome) {
      leafletControlHome.appendChild(leafletControlContainer);
    }
  }

  function initCesium() {
    if (cesiumViewer) return cesiumViewer;

    try {
      const Cesium = window.Cesium;

      // Basemaps 3D keyless: Esri (ArcGIS Online) + OpenStreetMap.
      // Nada aqui usa Cesium Ion, portanto nenhum token/API key é necessário.
      const imageryViewModels = [
        new Cesium.ProviderViewModel({
          name: 'ESRI Satélite',
          iconUrl: Cesium.buildModuleUrl('Widgets/Images/ImageryProviders/ArcGisMapServiceWorldImagery.png'),
          tooltip: 'Esri World Imagery',
          // creationFunction deve devolver um ImageryProvider (ou uma Promise dele);
          // o BaseLayerPicker é quem chama ImageryLayer.fromProviderAsync por dentro.
          creationFunction: () => Cesium.ArcGisMapServerImageryProvider.fromUrl(
            'https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer'
          )
        }),
        new Cesium.ProviderViewModel({
          name: 'ESRI Topográfico',
          iconUrl: Cesium.buildModuleUrl('Widgets/Images/ImageryProviders/ArcGisMapServiceWorldOcean.png'),
          tooltip: 'Esri World Topographic Map',
          creationFunction: () => Cesium.ArcGisMapServerImageryProvider.fromUrl(
            'https://services.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer'
          )
        }),
        new Cesium.ProviderViewModel({
          name: 'OpenStreetMap',
          iconUrl: Cesium.buildModuleUrl('Widgets/Images/ImageryProviders/openStreetMap.png'),
          tooltip: 'OpenStreetMap',
          creationFunction: () => new Cesium.OpenStreetMapImageryProvider({
            url: 'https://tile.openstreetmap.org/',
            credit: '© OpenStreetMap colaboradores'
          })
        })
      ];

      // Terreno global keyless (Re:Earth Terrain / Mapterhorn, CC BY 4.0),
      // no lugar do Cesium World Terrain que exige conta no Ion.
      const terrainViewModels = [
        new Cesium.ProviderViewModel({
          name: 'Relevo global',
          iconUrl: Cesium.buildModuleUrl('Widgets/Images/TerrainProviders/CesiumWorldTerrain.png'),
          tooltip: 'Re:Earth Terrain (quantized-mesh, sem API key)',
          creationFunction: () => Cesium.CesiumTerrainProvider.fromUrl(
            'https://terrain.reearth.land/cesium-mesh/ellipsoid',
            { requestVertexNormals: true }
          )
        }),
        new Cesium.ProviderViewModel({
          name: 'Sem relevo (elipsoide)',
          iconUrl: Cesium.buildModuleUrl('Widgets/Images/TerrainProviders/Ellipsoid.png'),
          tooltip: 'Elipsoide WGS84',
          creationFunction: () => new Cesium.EllipsoidTerrainProvider()
        })
      ];

      cesiumViewer = new Cesium.Viewer('cesiumContainer', {
        baseLayerPicker: true,
        imageryProviderViewModels: imageryViewModels,
        selectedImageryProviderViewModel: imageryViewModels[0],
        terrainProviderViewModels: terrainViewModels,
        selectedTerrainProviderViewModel: terrainViewModels[0],
        geocoder: false,
        homeButton: true,
        sceneModePicker: true,
        navigationHelpButton: false,
        animation: false,
        timeline: false,
        fullscreenButton: false,
        vrButton: false,
        infoBox: true,
        selectionIndicator: true
      });

      cesiumViewer.scene.verticalExaggeration = 1.0;

      cesiumViewer.camera.setView({
        destination: window.Cesium.Cartesian3.fromDegrees(-51.0, -24.5, 500000),
        orientation: {
          heading: window.Cesium.Math.toRadians(0),
          pitch: window.Cesium.Math.toRadians(-45),
          roll: 0.0
        }
      });

      console.log('Cesium Viewer initialized successfully');
      return cesiumViewer;
    } catch (error) {
      console.error('Error initializing Cesium:', error);
      return null;
    }
  }

  // Padrão de 16 bits rotacionado com o tempo: o traço "anda" ao longo da linha.
  // As linhas vêm orientadas de montante para jusante (scripts/escoamento.py).
  let escoamentoDash = null;
  function escoamentoDashPattern() {
    if (escoamentoDash) return escoamentoDash;
    const base = 0b0000000011111111;
    escoamentoDash = new window.Cesium.CallbackProperty(() => {
      const k = Math.floor(performance.now() / 60) % 16;
      return ((base << k) | (base >>> (16 - k))) & 0xffff;
    }, false);
    return escoamentoDash;
  }

  function convertLeafletLayerToCesium(entry) {
    if (!cesiumViewer) return;
    if (!entry.loaded) return;

    try {
      if (cesiumDataSources.has(entry.id)) {
        const existingSource = cesiumDataSources.get(entry.id);
        cesiumViewer.dataSources.remove(existingSource);
      }

      let featuresToDisplay = [];

      if (entry.currentFeatures && entry.currentFeatures.length > 0) {
        featuresToDisplay = entry.isProjected
          ? entry.currentFeatures.map(reprojectFeatureToWgs84).filter(Boolean)
          : entry.currentFeatures;
      } else if (entry.originalFeatures && entry.originalFeatures.length > 0) {
        featuresToDisplay = entry.isProjected
          ? entry.originalFeatures.map(reprojectFeatureToWgs84).filter(Boolean)
          : entry.originalFeatures;
      }

      if (!featuresToDisplay || featuresToDisplay.length === 0) return;

      const filteredGeoJSON = {
        type: 'FeatureCollection',
        features: featuresToDisplay
      };

      const dataSource = new window.Cesium.GeoJsonDataSource(entry.name);

      dataSource.load(filteredGeoJSON, {
        stroke: window.Cesium.Color.fromCssColorString('#3388ff'),
        fill: window.Cesium.Color.fromCssColorString('#3388ff').withAlpha(0.5),
        strokeWidth: 2,
        clampToGround: true
      }).then(() => {
        cesiumViewer.dataSources.add(dataSource);
        cesiumDataSources.set(entry.id, dataSource);

        const entities = dataSource.entities.values;

        entities.forEach((entity) => {
          // Build properties from Cesium's PropertyBag (preserves correct mapping even for MultiPolygon splits)
          const props = {};
          if (entity.properties) {
            const names = entity.properties.propertyNames;
            for (let i = 0; i < names.length; i++) {
              props[names[i]] = entity.properties[names[i]]?.getValue?.()
                ?? entity.properties[names[i]];
            }
          }
          const leafletStyle = styleForEntry(entry, props);

          if (entity.polygon) {
            const fillColor = window.Cesium.Color.fromCssColorString(leafletStyle.fillColor || '#3388ff');
            const strokeColor = window.Cesium.Color.fromCssColorString(leafletStyle.color || '#3388ff');
            const fillOpacity = leafletStyle.fillOpacity !== undefined ? leafletStyle.fillOpacity : 0.4;
            const strokeOpacity = leafletStyle.opacity !== undefined ? leafletStyle.opacity : 0.8;
            const isConstrucoes = entry.id === 'construcoes';

            if (isConstrucoes) {
              entity.polygon.heightReference = window.Cesium.HeightReference.RELATIVE_TO_GROUND;
              entity.polygon.extrudedHeightReference = window.Cesium.HeightReference.RELATIVE_TO_GROUND;
              entity.polygon.height = 0;
              entity.polygon.extrudedHeight = 5;
              entity.polygon.closeTop = true;
              entity.polygon.closeBottom = true;
            }

            if (fillOpacity > 0) {
              entity.polygon.material = fillColor.withAlpha(fillOpacity);
              entity.polygon.fill = true;
            } else {
              entity.polygon.fill = false;
            }

            entity.polygon.outline = true;
            entity.polygon.outlineColor = strokeColor.withAlpha(strokeOpacity);
            entity.polygon.outlineWidth = leafletStyle.weight || 1;
          } else if (entity.polyline) {
            const lineColor = window.Cesium.Color.fromCssColorString(leafletStyle.color || '#1f78b4');
            const lineOpacity = leafletStyle.opacity || 0.8;

            entity.polyline.material = entry.id === 'escoamento_fluxo'
              ? new window.Cesium.PolylineDashMaterialProperty({
                  // ciano claro: o azul do 2D some sobre o satélite
                  color: window.Cesium.Color.fromCssColorString('#67e8f9'),
                  gapColor: window.Cesium.Color.fromCssColorString('#0e7fa6').withAlpha(0.6),
                  dashLength: 24,
                  dashPattern: escoamentoDashPattern()
                })
              : lineColor.withAlpha(lineOpacity);
            entity.polyline.width = entry.id === 'escoamento_fluxo'
              ? 2 + 1.5 * (leafletStyle.weight || 1.5)
              : (leafletStyle.weight || 1.5);
            entity.polyline.clampToGround = true;
            entity.polyline.arcType = window.Cesium.ArcType.GEODESIC;
          } else if (entry.id === 'escoamento_cruzamentos') {
            // o GeoJsonDataSource cria um pino (billboard); aqui um ponto laranja como no 2D
            entity.billboard = undefined;
            entity.point = new window.Cesium.PointGraphics({
              pixelSize: 11,
              color: window.Cesium.Color.fromCssColorString('#f97316'),
              outlineColor: window.Cesium.Color.fromCssColorString('#7c2d12'),
              outlineWidth: 2,
              heightReference: window.Cesium.HeightReference.CLAMP_TO_GROUND,
              disableDepthTestDistance: Number.POSITIVE_INFINITY
            });
          } else if (entity.point) {
            const billboard = getPointBillboard(entry, { size: 28 });
            entity.point.show = false;
            entity.billboard = {
              image: billboard.url,
              width: billboard.size,
              height: billboard.size,
              verticalOrigin: window.Cesium.VerticalOrigin.CENTER,
              heightReference: window.Cesium.HeightReference.CLAMP_TO_GROUND
            };
          }

          if (Object.keys(props).length > 0) {
            entity.description = Object.entries(props)
              .map(([key, value]) => `<b>${key}:</b> ${value}`)
              .join('<br/>');
          }
        });

        console.log(`Loaded ${entry.name} into Cesium (${entities.length} entities)`);
      }).catch(error => {
        console.error(`Error loading ${entry.name}:`, error);
      });
    } catch (error) {
      console.error(`Error converting layer ${entry.name} to Cesium:`, error);
    }
  }

  function syncLayersToCesium() {
    if (!cesiumViewer) return;

    state.orderedEntries.forEach(entry => {
      const isVisible = state.map.hasLayer(entry.layer);
      const isLoaded = entry.loaded;

      if (isVisible && isLoaded) {
        convertLeafletLayerToCesium(entry);
      } else {
        if (cesiumDataSources.has(entry.id)) {
          const dataSource = cesiumDataSources.get(entry.id);
          cesiumViewer.dataSources.remove(dataSource);
          cesiumDataSources.delete(entry.id);
        }
      }
    });
  }

  function toggle3DView() {
    const cesiumContainer = document.getElementById('cesiumContainer');
    const toggleButton = document.getElementById('toggle3D');

    is3DMode = !is3DMode;

    if (is3DMode) {
      cesiumContainer.style.display = 'block';
      toggleButton.innerHTML = '<span class="toggle-icon">🗺️</span> Visão 2D';

      document.body.classList.add('mode-3d');
      if (state.animEscoamento) state.animEscoamento.refresh();  // pausa as partículas 2D
      moveControlsToHost();

      const terrainControl = document.getElementById('terrainExaggerationControl');
      if (terrainControl) {
        terrainControl.style.display = 'flex';
      }

      if (!cesiumViewer) {
        initCesium();
      }

      const leafletBounds = state.map.getBounds();
      const currentZoom = state.map.getZoom();
      const currentCenter = state.map.getCenter();

      setTimeout(() => {
        syncLayersToCesium();

        const zoomToHeight = (zoom) => {
          return Math.pow(2, 18 - zoom) * 1000;
        };

        const cameraHeight = zoomToHeight(currentZoom);
        const centerLon = currentCenter.lng;
        const centerLat = currentCenter.lat;
        const pitch = Math.max(-60, Math.min(-30, -30 - (currentZoom - 10) * 2));

        cesiumViewer.camera.flyTo({
          destination: window.Cesium.Cartesian3.fromDegrees(centerLon, centerLat, cameraHeight),
          orientation: {
            heading: window.Cesium.Math.toRadians(0),
            pitch: window.Cesium.Math.toRadians(pitch),
            roll: 0.0
          },
          duration: 1.5
        });
      }, 100);
    } else {
      if (cesiumViewer) {
        const camera = cesiumViewer.camera;
        const cameraPosition = camera.positionCartographic;

        const centerLon = window.Cesium.Math.toDegrees(cameraPosition.longitude);
        const centerLat = window.Cesium.Math.toDegrees(cameraPosition.latitude);
        const height = cameraPosition.height;

        const heightToZoom = (h) => {
          return Math.max(5, Math.min(18, 18 - Math.log2(h / 1000)));
        };

        const newZoom = Math.round(heightToZoom(height));

        state.map.setView([centerLat, centerLon], newZoom, {
          animate: false
        });
      }

      moveControlsToMap();
      document.body.classList.remove('mode-3d');
      if (state.animEscoamento) state.animEscoamento.refresh();

      const terrainControl = document.getElementById('terrainExaggerationControl');
      if (terrainControl) {
        terrainControl.style.display = 'none';
      }

      cesiumContainer.style.display = 'none';
      toggleButton.innerHTML = '<span class="toggle-icon">🌍</span> Visão 3D';
    }
  }

  function setup3DToggle() {
    const toggleButton = document.getElementById('toggle3D');
    if (toggleButton) {
      toggleButton.addEventListener('click', toggle3DView);
    }
  }

  function setupTerrainExaggeration() {
    const slider = document.getElementById('terrainExaggeration');
    const label = document.getElementById('terrainExaggerationVal');
    if (!slider) return;

    const update = () => {
      const value = Number(slider.value);
      if (cesiumViewer && cesiumViewer.scene) {
        cesiumViewer.scene.verticalExaggeration = value;
      }
      if (label) label.textContent = `${value.toFixed(1)}x`;
    };

    slider.addEventListener('input', update);
    update();
  }

  // ========================================
  // END CESIUM INTEGRATION
  // ========================================

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
