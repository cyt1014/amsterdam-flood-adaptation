import { readFileSync } from 'node:fs';

export const exposurePalette = JSON.parse(readFileSync(new URL('./exposure-palette.json', import.meta.url), 'utf8'));

// Use the map and scatterplot from the notebook explorer and preserve its embedded datasets.
export function styleExposureDashboard(spec) {
  const {hconcat, data} = spec.vconcat[0];
  const [map, scatter] = hconcat;
  const {vconcat, ...dashboard} = spec;
  const selection = spec.params.find(param => param.select);
  const selected = {param: selection.name, empty: false};
  map.name = 'exposure_map';
  scatter.name = 'exposure_scatter';
  selection.views = [map.name, scatter.name];
  selection.select.toggle = false;
  map.title = 'Neighborhood exposure rate';
  map.height = scatter.height = 340;
  map.mark.stroke = '#a5a5a5';
  map.mark.cursor = scatter.mark.cursor = 'pointer';
  map.encoding.color.condition.scale = {
    ...map.encoding.color.condition.scale,
    scheme: undefined,
    range: exposurePalette.mapRamp,
    interpolate: 'rgb',
  };
  map.encoding.color.value = exposurePalette.noData;
  map.encoding.color.condition.legend = {
    orient: 'bottom', direction: 'horizontal', gradientLength: 180,
    title: 'Confirmed high exposure (%)', titleLimit: 300,
  };
  map.encoding.stroke = {condition: {...selected, value: exposurePalette.selected}, value: '#a5a5a5'};
  map.encoding.strokeWidth = {condition: {...selected, value: 1.8}, value: 0.35};
  map.encoding.opacity.value = 0.25;
  scatter.title = 'Exposure rate and count';
  const pointColor = {condition: {...selected, value: exposurePalette.selected}, value: exposurePalette.standard};
  scatter.encoding.color = pointColor;
  scatter.encoding.opacity = {condition: {param: selection.name, value: 1}, value: 0.18};
  scatter.encoding.size = {condition: {...selected, value: 120}, value: 48};
  scatter.encoding.stroke = pointColor;
  scatter.encoding.strokeWidth = {condition: {...selected, value: 1.5}, value: 0.35};
  const tooltip = [
    {field: 'buurtnaam', title: 'Neighborhood', type: 'nominal'},
    {field: 'construction_period', title: 'Construction period', type: 'nominal'},
    {field: 'eligible_count', title: 'Eligible buildings', type: 'quantitative', format: ',.0f'},
    {field: 'high_exposure_label', title: 'Confirmed high-exposure buildings', type: 'nominal'},
    {field: 'exposure_rate_label', title: 'Confirmed exposure rate (lower bound)', type: 'nominal'},
    {field: 'upper_bound_label', title: 'Upper bound', type: 'nominal'},
    {field: 'coverage_label', title: 'Valid FCAB score coverage', type: 'nominal'},
  ];
  map.encoding.tooltip = [...tooltip, {field: 'score_status', title: 'Assessment', type: 'nominal'}];
  map.encoding.description = {field: 'map_description', type: 'nominal'};
  scatter.encoding.tooltip = tooltip;
  scatter.encoding.x.title = 'High-exposure rate (%)';
  scatter.encoding.x.scale = {domain: [0, 100], nice: false};
  scatter.encoding.y.title = 'High-exposure buildings';
  scatter.encoding.y.axis = {format: ',.0f', tickCount: 5};
  // The count for any single period cannot exceed the all-buildings count.
  const maximum = Math.max(...spec.datasets[data.name].map(row => row.high_exposure_count));
  scatter.encoding.y.scale = {domain: [0, Math.ceil(maximum / 50) * 50], nice: false};
  dashboard.hconcat = hconcat;
  dashboard.data = data;
  dashboard.spacing = 24;
  dashboard.config = {...spec.config,
    font: 'system-ui, sans-serif',
    view: {stroke: null},
    title: {anchor: 'start', fontSize: 15, fontWeight: 600, color: '#2b2b2b', offset: 14},
    axis: {labelFontSize: 12, titleFontSize: 13, titleFontWeight: 500,
      labelColor: '#4b4b4b', titleColor: '#4b4b4b', gridColor: '#ededed',
      domainColor: '#c8c8c8', tickColor: '#c8c8c8', titlePadding: 10},
    legend: {labelFontSize: 12, titleFontSize: 12, titleColor: '#4b4b4b', labelColor: '#4b4b4b'},
  };
  return dashboard;
}

export function exposureDashboardHtml(spec) {
  const json = JSON.stringify(spec).replaceAll('<', '\\u003c');
  return `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Building Exposure and Protection Priority</title>
<link rel="stylesheet" href="dashboard.css">
<link rel="stylesheet" href="../shared/chapter-theme.css">
<script defer src="../shared/vega.js"></script><script defer src="../shared/vega-lite.js"></script><script defer src="../shared/vega-embed.js"></script>
<script defer src="../shared/linked-neighborhood-charts.js"></script>
<script defer src="../priority/physical-dashboard-data.js"></script><script defer src="../priority/priority-dashboard-spec.js"></script>
<script defer src="construction-periods.js"></script><script defer src="dashboard.js"></script></head><body class="chapter-dashboard chapter-theme-exposure">
<main class="building-exposure-explorer" aria-label="Building Exposure and Protection Priority">
<div class="dashboard-toolbar">
  <div class="period-control"><label for="construction-period">Construction Period</label> <select id="construction-period"><option>All Buildings</option></select></div>
  <label class="period-control"><input type="checkbox" id="protection-priority" role="switch" aria-controls="chart"> Highlight Protection Priority</label>
  <label class="period-control"><input type="checkbox" id="historic-focus" role="switch" aria-controls="chart" disabled> Show Historic Building Focus</label>
</div>
<div class="dashboard-toolbar">
  <p id="selection-summary" role="status">All neighborhoods</p>
  <button type="button" id="reset">Clear selection</button>
</div>
<p id="status" role="alert" hidden></p><div id="chart"></div>
</main><script type="application/json" id="spec">${json}</script></body></html>\n`;
}
