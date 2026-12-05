import {readFileSync} from 'node:fs';

const darkPurple = '#54278F';
const weights = {elderly_pct: 0.25, children_pct: 0.25, poverty_2024_pct: 0.50};

const tooltipFields = [
  ['svi', 'SVI', '.3f', false],
  ['elderly_pct', 'Population aged 65 and over', '.1f', true],
  ['children_pct', 'Population under age 15', '.1f', true],
  ['poverty_2024_pct', 'Population living in poverty (2024)', '.1f', true],
  ['demographic_sensitivity', 'Demographic sensitivity', '.3f', false],
  ['economic_vulnerability', 'Economic vulnerability', '.3f', false],
];

function sviRanges() {
  const csv = new URL('../analysis/data/social_vulnerability/processed_v2/normalization_parameters.csv', import.meta.url);
  const [, ...lines] = readFileSync(csv, 'utf8').trim().split(/\r?\n/);
  return Object.fromEntries(lines.map(line => {
    const [field, minimum, maximum] = line.split(',');
    return [field, [Number(minimum), Number(maximum)]];
  }));
}

function rankingRows(neighborhoods) {
  const ranges = sviRanges();
  for (const field of Object.keys(weights)) {
    const [minimum, maximum] = ranges[field] ?? [];
    if (!Number.isFinite(minimum) || !Number.isFinite(maximum) || maximum <= minimum) {
      throw new Error('Invalid SVI normalization range for ' + field);
    }
  }
  return neighborhoods.map(row => {
    const {geometry, type, ...metrics} = row;
    // Use the published complete-case ranges and the original index weights.
    const normalized = Object.keys(weights).map(field => {
      if (!Number.isFinite(row.svi)) return null;
      const [minimum, maximum] = ranges[field];
      return (row[field] - minimum) / (maximum - minimum);
    });
    const contributions = Object.values(weights).map((weight, index) =>
      normalized[index] === null ? null : normalized[index] * weight);
    if (Number.isFinite(row.svi) && (
      Object.keys(weights).some(field => !Number.isFinite(row[field])) ||
      Math.abs(contributions.reduce((sum, part) => sum + part, 0) - row.svi) > 1e-12
    )) {
      throw new Error('Weighted SVI contributions disagree with the published score for ' + row.buurtcode);
    }
    return {...metrics, normalized, contributions};
  });
}

export function styleSviExplorer(spec, openingSvi) {
  const map = spec.vconcat[0].hconcat[0];
  const mapRows = spec.datasets[map.data.name];
  const mapFields = ['svi', ...Object.keys(openingSvi.style.scales)];
  const openingRows = new Map(openingSvi.features.map(feature => [feature.properties.buurtcode, feature]));
  if (openingRows.size !== openingSvi.features.length || openingRows.size !== mapRows.length ||
      new Set(mapRows.map(row => row.buurtcode)).size !== mapRows.length) {
    throw new Error('SVI opening and dashboard maps have different neighborhood coverage');
  }
  const neighborhoods = mapRows.map(row => {
    const opening = openingRows.get(row.buurtcode);
    if (!opening || opening.properties.svi_class !== row.svi_class ||
        mapFields.some(field => opening.properties[field] !== row[field])) {
      throw new Error('SVI opening and dashboard results disagree for ' + row.buurtcode);
    }
    return {...row, geometry: opening.geometry};
  });
  const selection = spec.params[0];
  const selected = {param: selection.name, empty: false};
  map.name = 'svi_map';
  selection.views = [map.name, 'svi_rank_bar'];
  selection.select.toggle = false;
  map.mark.cursor = 'pointer';

  const tooltip = [
    {field: 'buurtnaam', title: 'Neighborhood', type: 'nominal'},
    ...tooltipFields.map(([field, title]) => ({field: field + '_label', title, type: 'nominal'})),
  ];
  const displayValues = tooltipFields.map(([field,, format, percent]) => ({
    calculate: "isValid(datum." + field + ") ? format(datum." + field + ", '" + format + "')" +
      (percent ? " + '%'" : "") + " : 'Unavailable'",
    as: field + '_label',
  }));
  const description = ['datum.buurtnaam', ...tooltipFields.map(([field, title]) =>
    JSON.stringify('. ' + title + ': ') + ' + datum.' + field + '_label')].join(' + ');
  map.transform = [...(map.transform ?? []), ...displayValues, {calculate: description, as: 'neighborhood_description'}];
  map.encoding.tooltip = tooltip;
  map.encoding.description = {field: 'neighborhood_description', type: 'nominal'};
  map.encoding.stroke = {condition: {...selected, value: darkPurple}, value: openingSvi.style.boundary.edgecolor};
  map.encoding.strokeWidth = {condition: {...selected, value: 1.6}, value: openingSvi.style.boundary.linewidth * 4 / 3};
  map.encoding.opacity.value = 0.27;

  const {vconcat, ...dashboard} = spec;
  return {
    ...dashboard,
    datasets: {...spec.datasets, [map.data.name]: neighborhoods, sviRanking: rankingRows(neighborhoods)},
    usermeta: {...spec.usermeta, sviMapStyle: openingSvi.style},
    hconcat: [map],
    spacing: 20,
    resolve: {scale: {color: 'independent'}},
    config: {...spec.config,
      font: 'system-ui, sans-serif', view: {stroke: null},
      title: {anchor: 'start', fontSize: 15, fontWeight: 600, color: '#2b2b2b', offset: 14},
      axis: {labelFontSize: 12, titleFontSize: 13, titleFontWeight: 500,
        labelColor: '#4b4b4b', titleColor: '#4b4b4b', gridColor: '#ebe7ef',
        domainColor: '#c9c1cf', tickColor: '#c9c1cf', titlePadding: 10},
      legend: {labelFontSize: 12, titleFontSize: 12, titleColor: '#4b4b4b', labelColor: '#4b4b4b'},
    },
  };
}

export function sviExplorerHtml(spec) {
  const json = JSON.stringify(spec).replaceAll('<', '\\u003c');
  const scripts = ['vega', 'vega-lite', 'vega-embed'].map(name => '<script defer src="../shared/' + name + '.js"></script>').join('');
  return '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">' +
    '<meta name="viewport" content="width=device-width, initial-scale=1">' +
    '<title>Interactive social vulnerability dashboard</title><link rel="stylesheet" href="explorer.css">' +
    '<link rel="stylesheet" href="../shared/chapter-theme.css">' +
    scripts + '<script defer src="svi-dashboard.js"></script></head><body class="chapter-dashboard chapter-theme-vulnerability">' +
    '<main aria-label="Interactive social vulnerability dashboard"><div class="dashboard-toolbar">' +
    '<div class="dashboard-controls">' +
    '<div class="indicator-control"><label for="indicator">Indicator</label> <select id="indicator">' +
    '<option value="svi">Social Vulnerability Index</option>' +
    '<option value="elderly_pct">Population Aged 65 and Over</option>' +
    '<option value="children_pct">Population Under Age 15</option>' +
    '<option value="poverty_2024_pct">Population Living in Poverty</option>' +
    '</select></div><label class="weights-control" id="weights-control">' +
    '<input type="checkbox" id="apply-weights" role="switch" aria-controls="chart" checked> Apply Weights</label></div>' +
    '<p id="selection-summary" role="status">All neighborhoods</p>' +
    '<button type="button" id="reset">Clear selection</button></div>' +
    '<p id="status" role="alert" hidden></p><div id="chart"></div></main>' +
    '<script type="application/json" id="spec">' + json + '</script></body></html>\n';
}
