const container = document.getElementById('chart');
const source = JSON.parse(document.getElementById('spec').textContent);
const reset = document.getElementById('reset');
const summary = document.getElementById('selection-summary');
const status = document.getElementById('status');
const {name: selection} = source.params.find(param => param.select);
const selectionStore = selection + '_store';
const periodSelect = document.getElementById('construction-period');
const protectionToggle = document.getElementById('protection-priority');
const historicToggle = document.getElementById('historic-focus');
const allBuildings = periodSelect.value;
const baseRows = source.datasets[source.data.name];
const themeAccent = getComputedStyle(document.body).getPropertyValue('--chapter-accent').trim();
const [map, scatter] = source.hconcat;
const protection = createPriorityDashboard({
  ...physicalDashboardData,
  colors: {...physicalDashboardData.colors, priority: themeAccent},
}, {selection, mapName: map.name, pointsName: scatter.name, accent: themeAccent});
const protectionRows = new Map(protection.rows.map(row => [row.buurtcode, row]));
const legend = createLegend();
map.encoding.stroke.condition.value = themeAccent;
scatter.encoding.color.condition.value = themeAccent;
scatter.encoding.stroke.condition.value = themeAccent;
for (const period of Object.keys(constructionPeriodCounts)) {
  periodSelect.add(new Option(period, period));
}

let browsePeriod = allBuildings;
let active;
let selectedCode;
let lastWidth = 0;
let queue = Promise.resolve();

function formatPercentage(value) {
  return value.toFixed(2) + '%';
}

function periodRows(period) {
  return baseRows.map(base => {
    const row = {...base, construction_period: period};
    if (period !== allBuildings) {
      const [eligible, high, valid] = constructionPeriodCounts[period][row.buurtcode] ?? [0, 0, 0];
      row.eligible_count = eligible;
      row.high_exposure_count = high;
      row.exposure_rate_lower = eligible ? high / eligible * 100 : null;
      row.exposure_rate_upper = eligible ? (high + (eligible - valid)) / eligible * 100 : null;
      row.coverage_rate = eligible ? valid / eligible * 100 : null;
    }
    const assessed = row.coverage_rate > 0;
    row.high_exposure_label = assessed ? row.high_exposure_count.toLocaleString('en-US') : 'Not assessed';
    row.exposure_rate_label = assessed ? formatPercentage(row.exposure_rate_lower) : 'Not assessed';
    row.upper_bound_label = assessed ? formatPercentage(row.exposure_rate_upper) : 'Not assessed';
    row.coverage_label = row.eligible_count ? formatPercentage(row.coverage_rate) : 'Not applicable';
    row.map_description = [
      row.buurtnaam,
      'Construction period: ' + period,
      'Eligible buildings: ' + row.eligible_count.toLocaleString('en-US'),
      'Confirmed high-exposure buildings: ' + row.high_exposure_label,
      'Confirmed exposure rate: ' + row.exposure_rate_label,
      'Valid FCAB score coverage: ' + row.coverage_label,
    ].join('. ');
    return row;
  });
}

function layout(spec, width) {
  const [map, scatter] = spec.hconcat;
  // Allow room for the scatterplot's y-axis labels and the gap between panels.
  if (width >= 620) {
    const panelWidth = Math.floor((width - 104) / 2);
    map.width = scatter.width = panelWidth;
    map.height = scatter.height = Math.min(340, Math.round(panelWidth * .78));
  } else {
    spec.vconcat = spec.hconcat;
    delete spec.hconcat;
    map.width = Math.max(150, width - 12);
    scatter.width = Math.max(150, width - 76);
    map.height = scatter.height = Math.min(280, Math.round(width * .8));
    scatter.encoding.x.axis = {tickCount: 5};
  }
  return spec;
}

function resizeFrame() {
  if (window.parent === window) return;
  const targetOrigin = location.protocol === 'file:' ? '*' : location.origin;
  window.parent.postMessage({type: 'amsterdam-explorer-height', height: document.querySelector('main').offsetHeight}, targetOrigin);
}

function exposureLabel(row) {
  if (!(row.coverage_rate > 0)) {
    return row.eligible_count === 0 ? 'No eligible buildings' : 'No valid FCAB scores';
  }
  return row.exposure_rate_label + ' high exposure · ' + row.high_exposure_label + ' buildings';
}

function createLegend() {
  const rateScale = map.encoding.color.condition.scale;
  const legend = document.createElement('div');
  legend.className = 'exposure-legend';
  legend.setAttribute('role', 'group');
  legend.setAttribute('aria-label', 'Map legend');
  container.after(legend);

  const rate = document.createElement('div');
  rate.className = 'exposure-rate-key';
  const rateTitle = document.createElement('span');
  rateTitle.textContent = 'Confirmed high exposure (%)';
  const bar = document.createElement('div');
  bar.className = 'exposure-rate-key-bar';
  bar.style.backgroundImage = 'linear-gradient(to right, ' + rateScale.range.join(', ') + ')';
  const ticks = document.createElement('div');
  ticks.className = 'exposure-rate-key-ticks';
  const [minimum, maximum] = rateScale.domain;
  for (let step = 0; step <= 5; step++) {
    const tick = document.createElement('span');
    tick.textContent = minimum + (maximum - minimum) * step / 5;
    ticks.append(tick);
  }
  rate.append(rateTitle, bar, ticks);

  const categorical = showHistoric => {
    const {domain, range} = protection.categoryColor(showHistoric, physicalDashboardData.colors.other).scale;
    const list = document.createElement('ul');
    list.className = 'exposure-categorical-key';
    for (const [index, label] of domain.entries()) {
      const item = document.createElement('li');
      const swatch = document.createElement('span');
      swatch.className = 'exposure-legend-swatch';
      swatch.style.backgroundColor = range[index];
      item.append(swatch, label);
      list.append(item);
    }
    return list;
  };
  const keys = [rate, categorical(false), categorical(true)];
  legend.append(...keys);
  const selectKey = index => {
    keys.forEach((key, entry) => key.setAttribute('aria-hidden', String(index !== entry)));
  };
  selectKey(0);
  return selectKey;
}

function withThresholds(chart, visible) {
  const {title, width, height, ...points} = chart;
  const {rate, count} = physicalDashboardData.thresholds;
  const {x, y} = points.encoding;
  const data = {values: visible ? [{}] : []};
  const guide = {type: 'rule', stroke: '#666', strokeDash: [5, 4], strokeWidth: 1};
  const note = {type: 'text', fontSize: 11, color: '#444'};
  const xAt = datum => ({...x, field: undefined, datum});
  const yAt = datum => ({...y, field: undefined, datum});
  return {
    title, width, height,
    layer: [
      {data, mark: guide, encoding: {x: xAt(rate)}},
      {data, mark: guide, encoding: {y: yAt(count)}},
      points,
      {
        data, mark: {...note, align: 'left', baseline: 'top', dx: 6, dy: 3},
        encoding: {
          x: xAt(rate), y: yAt(y.scale.domain[1]),
          text: {value: 'P80 rate · ' + rate.toFixed(2) + '%'},
        },
      },
      {
        data, mark: {...note, align: 'right', baseline: 'bottom', dx: -5, dy: -4},
        encoding: {x: xAt(100), y: yAt(count), text: {value: 'P80 count · ' + count}},
      },
    ],
  };
}

function dashboard(width) {
  const spec = layout(structuredClone(source), width);
  const panels = spec.hconcat ?? spec.vconcat;
  const [visibleMap, visibleScatter] = panels;
  const priority = protectionToggle.checked;
  const showHistoric = historicToggle.checked;
  let rows = periodRows(priority ? allBuildings : browsePeriod);
  let label = exposureLabel;
  visibleMap.encoding.color.condition.legend = null;
  if (priority) {
    rows = rows.map(row => ({...protectionRows.get(row.buurtcode), ...row}));
    label = row => protection.selectionLabel(row, showHistoric);
    const {colors} = physicalDashboardData;
    const markDetails = protection.markDetails(showHistoric);
    Object.assign(visibleMap.encoding, markDetails, {
      color: {...protection.categoryColor(showHistoric, colors.other), legend: null},
    });
    Object.assign(visibleScatter.encoding, markDetails, {
      color: {...protection.categoryColor(showHistoric, '#C9C9C9'), legend: null},
      stroke: {...visibleScatter.encoding.stroke, value: '#949494'},
    });
  }
  panels[1] = withThresholds(visibleScatter, priority);
  spec.datasets[source.data.name] = rows;
  return {spec, rows, label, key: priority ? (showHistoric ? 2 : 1) : 0};
}

function updateSummary(view, rows, label) {
  if (active?.view !== view) return;
  const stored = view.data(selectionStore);
  selectedCode = stored[0]?.values[0];
  const row = rows.find(row => row.buurtcode === selectedCode);
  summary.toggleAttribute('data-selected', Boolean(row));
  summary.textContent = row ? row.buurtnaam + ' · ' + label(row) : 'All neighborhoods';
  resizeFrame();
}

function scheduleRender() {
  queue = queue.then(async () => {
    const {spec, rows, label, key} = dashboard(lastWidth);
    const previous = active;
    active = undefined;
    previous?.finalize();
    active = await vegaEmbed(container, spec, {actions: false, renderer: 'svg'});
    legend(key);
    const view = active.view;
    view.addSignalListener(selection, () => view.runAfter(() => updateSummary(view, rows, label)));
    if (selectedCode) {
      await view.change(selectionStore, vega.changeset().insert({
        unit: map.name, fields: [{type: 'E', field: 'buurtcode'}], values: [selectedCode],
      })).runAsync();
    }
    status.hidden = true;
    updateSummary(view, rows, label);
  }).catch(error => {
    status.hidden = false;
    status.textContent = 'The interactive dashboard could not load. Please reload this page.';
    console.error(error);
    resizeFrame();
  });
}

periodSelect.addEventListener('change', () => {
  if (protectionToggle.checked) return;
  browsePeriod = periodSelect.value;
  if (lastWidth) scheduleRender();
});
protectionToggle.addEventListener('change', () => {
  const enabled = protectionToggle.checked;
  periodSelect.value = enabled ? allBuildings : browsePeriod;
  periodSelect.disabled = enabled;
  historicToggle.disabled = !enabled;
  if (!enabled) historicToggle.checked = false;
  if (lastWidth) scheduleRender();
});
historicToggle.addEventListener('change', () => {
  if (lastWidth) scheduleRender();
});
reset.addEventListener('click', () => {
  queue = queue.then(async () => {
    if (!active) return;
    await active.view.change(selectionStore, vega.changeset().remove(() => true)).runAsync();
  });
});
new ResizeObserver(() => {
  const width = Math.floor(container.clientWidth);
  if (width > 0 && width !== lastWidth) {
    lastWidth = width;
    scheduleRender();
  }
  resizeFrame();
}).observe(document.querySelector('main'));
window.addEventListener('load', resizeFrame);
