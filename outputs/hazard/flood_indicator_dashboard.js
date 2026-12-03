const main = document.querySelector('main');
const select = document.querySelector('#indicator');
const highlight = document.querySelector('#highlight-top15');
const chart = document.querySelector('#dashboard');
const status = document.querySelector('#chart-status');
const saved = JSON.parse(document.querySelector('#notebook-spec').textContent);
const [map, ranking] = saved.hconcat;
const [indicator, neighborhood] = saved.params;
const themeAccent = getComputedStyle(document.body).getPropertyValue('--chapter-accent').trim();
const selected = {param: neighborhood.name, empty: false};
const labels = new Map([
  ['flood_mean', 'Mean Flood Depth (cm)'],
  ['flood_median', 'Median Flood Depth (cm)']
]);

for (const [index, field] of indicator.bind.options.entries()) {
  const option = new Option(labels.get(field) ?? indicator.bind.labels[index], field);
  select.add(option);
}
select.value = 'flood_median';

const isDepth = field => "(" + field + " === 'flood_mean' || " + field + " === 'flood_median')";
const unit = field => "(" + isDepth(field) + " ? ' cm' : '%')";
const selectedValue = {field: 'Display_Label', type: 'nominal', title: 'Selected value'};
const displayFields = [
  {calculate: 'datum.Value * (' + isDepth('datum.Indicator') + ' ? 100 : 1)', as: 'Display_Value'},
  {calculate: "format(datum.Display_Value, '.2f') + " + unit('datum.Indicator'), as: 'Display_Label'}
];

const mapLegend = map.encoding.color.legend;
mapLegend.title = 'Relative indicator level';
mapLegend.direction = 'vertical';
mapLegend.columns = 1;
mapLegend.rowPadding = 0;
mapLegend.offset = 4;
map.encoding.tooltip = [
  map.encoding.tooltip[0],
  selectedValue,
  {...map.encoding.tooltip[1], title: 'Relative indicator level'},
  map.encoding.tooltip.at(-1)
];
ranking.encoding.tooltip = [ranking.encoding.tooltip[0], selectedValue];
ranking.encoding.x.field = 'Display_Value';
ranking.encoding.x.title = null;
ranking.encoding.y.title = null;
for (const panel of [map, ranking]) {
  panel.transform[1] = {filter: 'datum.Indicator === selectedIndicator'};
  panel.transform.push(...displayFields);
}

// Use the ranking's ordered window so the map highlights the same Top 15.
const rankWindow = ranking.transform.find(transform => transform.window?.some(operation => operation.as === 'rank'));
map.transform.splice(2, 0, structuredClone(rankWindow));
const highlightTop = 'highlightTop15 && datum.rank <= 15';
map.encoding.color.condition = {test: 'highlightTop15 && datum.rank > 15', value: '#e3e8ec'};
map.encoding.stroke = {condition: {...selected, value: themeAccent}, value: map.mark.stroke};
map.encoding.strokeWidth = {
  condition: [{...selected, value: 1.4}, {test: highlightTop, value: 0.55}], value: map.mark.strokeWidth,
};
ranking.encoding.stroke = {condition: {...selected, value: themeAccent}, value: null};
ranking.encoding.strokeWidth = {condition: {...selected, value: 1.3}, value: 0};

map.title = 'Neighborhood Map';
const base = {
  $schema: saved.$schema,
  data: saved.data,
  datasets: saved.datasets,
  params: [
    {name: 'selectedIndicator', value: select.value},
    {name: 'highlightTop15', value: highlight.checked},
    neighborhood
  ],
  resolve: saved.resolve,
  config: {...saved.config, font: 'system-ui, sans-serif', background: 'transparent'},
  padding: {top: 6, right: 28, bottom: 6, left: 6}
};
base.config.axis = {...saved.config.axis, labelFontSize: 11};
base.config.title = {...saved.config.title, offset: 10};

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

function showError(error) {
  status.textContent = 'The interactive figure could not load.';
  console.error(error);
  sendHeight();
}

function render() {
  const available = chart.clientWidth;
  if (available < 160 || available === lastWidth) return;
  lastWidth = available;
  pending = pending.then(async () => {
    const compact = available < 790;
    const labelLimit = compact ? Math.min(175, Math.floor(available * 0.41)) : 172;
    map.width = compact ? available - 14 : Math.floor(available * 0.52);
    map.height = Math.round(map.width * 0.67);
    mapLegend.orient = map.width < 550 ? 'bottom' : 'bottom-left';
    chart.dataset.legendPosition = mapLegend.orient;
    ranking.width = Math.max(110, available - labelLimit - (compact ? 40 : map.width + 66));
    ranking.height = compact ? 340 : map.height;
    ranking.encoding.y.axis = {labelLimit};
    ranking.encoding.x.axis = {
      labelExpr: "format(datum.value, '~g') + " + unit('selectedIndicator'),
      labelFlush: true,
      tickCount: ranking.width < 200 ? 3 : 5
    };
    base.params[0].value = select.value;
    base.params[1].value = highlight.checked;
    const panels = compact ? {vconcat: [map, ranking], center: true} : {hconcat: [map, ranking]};
    active?.view.finalize();
    // Clone the panels before rendering so a resize can update the layout independently.
    active = await vegaEmbed(chart, structuredClone({...base, ...panels, spacing: compact ? 22 : 16}), {
      actions: false, renderer: 'svg', tooltip: {theme: 'light'}
    });
    select.disabled = false;
    highlight.disabled = false;
    status.textContent = '';
    sendHeight();
  }).catch(showError);
}

select.addEventListener('change', () => {
  const value = select.value;
  pending = pending.then(() => active?.view.signal('selectedIndicator', value).runAsync()).catch(showError);
});
highlight.addEventListener('change', () => {
  const enabled = highlight.checked;
  pending = pending.then(() => active?.view.signal('highlightTop15', enabled).runAsync()).catch(showError);
});
new ResizeObserver(() => { render(); sendHeight(); }).observe(main);
render();
