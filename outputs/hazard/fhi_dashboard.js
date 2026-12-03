const main = document.querySelector('main');
const chart = document.querySelector('#vis');
const highlight = document.querySelector('#highlight-top15');
const saved = JSON.parse(document.querySelector('#fhi-spec').textContent);
const [map, ranking] = saved.hconcat;
const themeAccent = getComputedStyle(document.body).getPropertyValue('--chapter-accent').trim();
const selected = {param: 'neighborhood', empty: false};
const bars = ranking.layer.find(layer => layer.name === 'fhi_bars');
map.encoding.stroke = {condition: {...selected, value: themeAccent}, value: map.mark.stroke};
map.encoding.strokeWidth = {condition: {...selected, value: 1.4}, value: map.mark.strokeWidth};
bars.encoding = {
  ...bars.encoding,
  stroke: {condition: {...selected, value: themeAccent}, value: null},
  strokeWidth: {condition: {...selected, value: 1.3}, value: 0},
};
const base = {...saved};
delete base.hconcat;
const highlightMode = {name: 'highlightTop15', value: highlight.checked};
base.params = [...base.params, highlightMode];

const color = map.encoding.color;
const groups = color.scale;
const fhiLevels = {
  domain: ['Very Low', 'Low', 'Moderate', 'High', 'Very High'],
  range: ['#eff3ff', '#bdd7e7', '#6baed6', '#3182bd', '#08519c']
};
map.transform.push({
  calculate: 'highlightTop15 ? datum.map_group : datum.flood_hazard_class',
  as: 'display_level'
});
color.field = 'display_level';
color.title = 'Map level';
function applyDisplayScale(compiled) {
  const scale = compiled.scales.find(item => item.name === 'fhi_map_color');
  scale.domain = {signal: 'highlightTop15 ? ' + JSON.stringify(groups.domain) + ' : ' + JSON.stringify(fhiLevels.domain)};
  scale.range = {signal: 'highlightTop15 ? ' + JSON.stringify(groups.range) + ' : ' + JSON.stringify(fhiLevels.range)};
  const mapGroup = compiled.marks.find(item => item.name === 'fhi_map_group');
  const legend = mapGroup.legends.find(item => item.fill === scale.name);
  legend.title = {signal: "highlightTop15 ? '' : 'Relative flood hazard level'"};
  return compiled;
}
map.encoding.tooltip[2] = {field: 'display_level', type: 'nominal', title: 'Map level'};

let active;
let lastWidth = 0;
let pending = Promise.resolve();

function sendHeight() {
  if (window.parent === window) return;
  const origin = location.protocol === 'file:' ? '*' : location.origin;
  window.parent.postMessage({
    type: 'amsterdam-single-map-height',
    height: Math.ceil(main.getBoundingClientRect().height)
  }, origin);
}

function render() {
  const available = chart.clientWidth;
  if (available < 160 || available === lastWidth) return;
  lastWidth = available;
  pending = pending.then(async () => {
    const compact = available < 790;
    const labelLimit = compact ? Math.min(175, Math.floor(available * 0.38)) : 172;
    map.width = compact ? available - 14 : Math.floor(available * 0.52);
    map.height = Math.round(map.width * 0.67);
    const legend = map.encoding.color.legend;
    legend.orient = map.width < 550 ? 'bottom' : 'bottom-left';
    chart.dataset.legendPosition = legend.orient;
    ranking.width = Math.max(100, available - labelLimit - (compact ? 36 : map.width + 52));
    ranking.height = compact ? 340 : map.height;
    ranking.encoding.y.axis = {labelLimit};
    ranking.encoding.x.axis.tickCount = ranking.width < 200 ? 3 : 5;
    const panels = compact ? {vconcat: [map, ranking], center: true} : {hconcat: [map, ranking]};
    highlightMode.value = highlight.checked;
    active?.view.finalize();
    active = await vegaEmbed(chart, structuredClone({...base, ...panels}), {
      actions: false, renderer: 'svg', tooltip: {theme: 'light'}, patch: applyDisplayScale
    });
    highlight.disabled = false;
    sendHeight();
  }).catch(error => {
    document.querySelector('#chart-status').hidden = false;
    console.error(error);
    sendHeight();
  });
}

highlight.addEventListener('change', () => {
  const enabled = highlight.checked;
  pending = pending.then(() => active?.view.signal('highlightTop15', enabled).runAsync()).catch(error => {
    document.querySelector('#chart-status').hidden = false;
    console.error(error);
  });
});
new ResizeObserver(() => { render(); sendHeight(); }).observe(main);
render();
