// Export saved Notebook visuals for the Quarto pages. This script does not run analysis cells.
import fs from 'node:fs';
import { execFileSync } from 'node:child_process';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import { exposurePalette, styleExposureDashboard, exposureDashboardHtml } from './exposure-dashboard.mjs';
import { styleSviExplorer, sviExplorerHtml } from './svi-explorer.mjs';

const website = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const project = path.join(website, 'analysis');
const output = path.join(website, 'outputs');
const dependencies = path.join(output, 'shared');
const files = {
  exposure: '02_building_exposure_analysis.ipynb',
  vulnerability: '03_social_vulnerability_analysis_v2.ipynb',
  priority: '04_integrated_assessment_v2.ipynb',
};
const notebooks = Object.fromEntries(Object.entries(files).map(([chapter, file]) =>
  [chapter, JSON.parse(fs.readFileSync(path.join(project, file), 'utf8')).cells]));

for (const dir of ['shared', ...Object.keys(files)]) {
  fs.mkdirSync(path.join(output, dir), { recursive: true });
}
const libraries = ['vega', 'vega-lite', 'vega-embed'];
for (const [i, name] of libraries.entries()) {
  if (!fs.existsSync(path.join(dependencies, name + '.js'))) throw new Error('Missing bundled ' + name);
}

function saved(chapter, cell, mime, accept = () => true) {
  // Notebook 02 added eight cells before its interactive section.
  if (chapter === 'exposure' && cell >= 160) cell += 8;
  const value = notebooks[chapter][cell].outputs
    .map(item => item.data?.[mime])
    .filter(Boolean)
    .map(item => Array.isArray(item) ? item.join('') : item)
    .find(accept);
  if (!value) throw new Error(chapter + ' cell ' + cell + ' has no saved ' + mime);
  return value;
}

function chart(chapter, cell) {
  const html = saved(chapter, cell, 'text/html', value => value.includes('vegaEmbed'));
  const start = html.indexOf('})({') + 3;
  const end = html.lastIndexOf(', {"mode": "vega-lite"}');
  if (start < 3 || end <= start) {
    // The saved Altair template passes its spec and options to the chart function.
    const match = html.match(/\}\)\((\{[\s\S]*\}),\s*\{"mode":\s*"vega-lite"\s*\}\s*\);/);
    if (!match) throw new Error('Saved Altair specification format changed at ' + cell);
    return JSON.parse(match[1]);
  }
  return JSON.parse(html.slice(start, end));
}

const images = {
  exposure: { 'exposure-count': 94, 'score-coverage': 97, 'historic-buildings': 150 },
  vulnerability: { 'data-completeness': 20, 'indicator-distributions': 25, 'svi-classes': 55, 'ranking-sensitivity': 76 },
  priority: { 'physical-priorities': 139, 'equity-scatter': 56, 'integrated-priorities': 162, 'candidate-sensitivity': 87 },
};
for (const [chapter, figures] of Object.entries(images)) {
  for (const [name, cell] of Object.entries(figures)) {
    fs.writeFileSync(path.join(output, chapter, name + '.png'),
      Buffer.from(saved(chapter, cell, 'image/png'), 'base64'));
  }
}

const context = vm.createContext({ console, setTimeout, clearTimeout, performance, structuredClone });
for (const file of libraries.slice(0, 2)) {
  vm.runInContext(fs.readFileSync(path.join(output, 'shared', file + '.js'), 'utf8'), context);
}
async function svg(chapter, name, spec) {
  const compiled = context.vegaLite.compile(spec).spec;
  const view = new context.vega.View(context.vega.parse(compiled), { renderer: 'none' }).initialize();
  try {
    await view.runAsync();
    fs.writeFileSync(path.join(output, chapter, name + '.svg'), await view.toSVG());
  } finally {
    view.finalize();
  }
}

const exposure = chart('exposure', 171);
const [map, scatter] = exposure.vconcat[0].hconcat;
const mapRows = exposure.datasets[exposure.vconcat[0].data.name];
if (mapRows.length !== 517 || mapRows.filter(row => row.coverage_rate > 0).length !== 512) {
  throw new Error('Unexpected exposure coverage in the saved Notebook chart');
}
map.mark.invalid = null;
map.encoding.color.condition.test = 'isValid(datum.coverage_rate) && datum.coverage_rate > 0';
map.encoding.color.condition.field = 'rate_color_value';
map.encoding.color.condition.title = 'Confirmed rate (%)';
map.encoding.tooltip = [
  { field: 'buurtnaam', type: 'nominal', title: 'Neighborhood' },
  { field: 'eligible_count', type: 'quantitative', title: 'Eligible buildings', format: ',.0f' },
  { field: 'high_exposure_count', type: 'quantitative', title: 'Confirmed high exposure (buildings)', format: ',.0f' },
  ...[['exposure_rate_lower', 'Lower bound (%)'], ['exposure_rate_upper', 'Upper bound (%)'],
    ['coverage_rate', 'Valid score coverage (%)']].map(([field, title]) =>
    ({ field, type: 'quantitative', title, format: '.2f' })),
];
map.encoding.tooltip.splice(1, 0, { field: 'score_status', type: 'nominal', title: 'Assessment' });
map.transform = [...(map.transform ?? []), {
  // Supply a color-scale input for missing rates. The condition still sends them to gray.
  calculate: 'isValid(datum.exposure_rate_lower) ? datum.exposure_rate_lower : 0',
  as: 'rate_color_value',
}, {
  calculate: "datum.eligible_count === 0 ? 'No eligible buildings' : datum.coverage_rate === 0 ? 'No valid FCAB scores' : 'At least one valid FCAB score'",
  as: 'score_status',
}];
scatter.transform = [...(scatter.transform ?? []), { filter: 'datum.coverage_rate > 0' }];
scatter.encoding.x.title = 'Confirmed high exposure (%)';
scatter.title = 'Confirmed exposure among neighborhoods with valid scores';
exposure.resolve = { scale: { color: 'independent' } };

// The standardized opening rate and count SVGs are produced by export-single-maps.py.

for (const [file, cell, limit, decimals, suffix] of [
  ['use-rates', 123, 45, '.2f', '%'],
  ['use-counts', 124, 17500, ',.0f', ''],
]) {
  const spec = chart('exposure', cell);
  const {x, y, tooltip} = spec.encoding;
  const field = x.field;
  const rankedUses = [...spec.datasets[spec.data.name]]
    .sort((left, right) => right[field] - left[field])
    .map(row => row[y.field]);
  const {mark, title, ...base} = spec;
  await svg('exposure', file, {
    ...base,
    width: 355,
    height: 290,
    background: 'transparent',
    config: {...spec.config, view: {stroke: null}},
    transform: [{
      calculate: 'format(datum.' + field + ', ' + JSON.stringify(decimals) + ') + ' + JSON.stringify(suffix),
      as: 'display_value',
    }],
    encoding: {
      x: {...x, scale: {domain: [0, limit], nice: false}},
      y: {...y, sort: null, title: null, scale: {domain: rankedUses}},
      tooltip,
    },
    layer: [
      {mark: {type: 'bar', color: exposurePalette.standard}},
      {
        mark: {type: 'text', align: 'left', baseline: 'middle', dx: 5, color: '#2b2b2b', fontSize: 12},
        encoding: {text: {field: 'display_value', type: 'nominal'}},
      },
    ],
  });
}

const constructionPeriod = chart('exposure', 138);
const {data, datasets, config, encoding, $schema} = constructionPeriod;
await svg('exposure', 'construction-period', {
  $schema,
  data,
  datasets,
  width: 480,
  height: 266,
  background: 'transparent',
  config: {...config, view: {stroke: null}},
  transform: [{calculate: 'format(datum.exposure_rate, ".2f") + "%"', as: 'rate_label'}],
  encoding: {
    x: {...encoding.x, scale: {domain: encoding.x.sort}, axis: {labelAngle: 0, labelFontSize: 12}},
    y: {...encoding.y, scale: {domain: [0, 45], nice: false}},
    tooltip: encoding.tooltip,
  },
  layer: [
    {
      mark: {type: 'bar', size: 48},
      encoding: {color: {
        condition: [
          {test: "datum.construction_period === 'Pre-1900'", value: exposurePalette.highlight},
          {test: "datum.construction_period === 'Unknown'", value: exposurePalette.noData},
        ],
        value: exposurePalette.context,
      }},
    },
    {
      mark: {type: 'text', baseline: 'bottom', dy: -4, color: '#2b2b2b', fontSize: 12},
      encoding: {text: {field: 'rate_label', type: 'nominal'}},
    },
  ],
});

function explorer(chapter, label, spec) {
  const encodedSpec = JSON.stringify(spec).replaceAll('<', '\\u003c');
  const controls = '<button type="button" id="reset">Clear selection</button><p id="status" role="status" hidden></p>';
  fs.writeFileSync(path.join(output, chapter, 'neighborhood-explorer.html'),
    '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">' +
    '<meta name="viewport" content="width=device-width, initial-scale=1">' +
    '<title>' + label + '</title><link rel="stylesheet" href="../shared/explorer.css">' +
    libraries.map(name => '<script defer src="../shared/' + name + '.js"></script>').join('') +
    '<script defer src="../shared/explorer.js"></script></head><body>' +
    '<main aria-label="' + label + '">' + controls + '<div id="chart"></div></main>' +
    '<script type="application/json" id="spec">' + encodedSpec + '</script></body></html>\n');
}

fs.writeFileSync(path.join(output, 'exposure', 'neighborhood-explorer.html'),
  exposureDashboardHtml(styleExposureDashboard(exposure)));
// Read the saved classes and the same projected shapes and palette as the opening map.
const openingSvi = JSON.parse(execFileSync(process.env.SVI_PYTHON || 'python',
  [path.join(website, 'tools', 'export-svi-map.py'), '--dashboard-data'],
  { encoding: 'utf8', maxBuffer: 8 * 1024 * 1024 }));
fs.writeFileSync(path.join(output, 'vulnerability', 'neighborhood-explorer.html'),
  sviExplorerHtml(styleSviExplorer(chart('vulnerability', 95), openingSvi)));
explorer('priority', 'Neighborhood social equity explorer', chart('priority', 106));

