function projectedNeighborhoodMap(bounds, width) {
  const [left, bottom, right, top] = bounds;
  const scale = (width - 4) / (right - left);
  return {
    width,
    height: Math.ceil((top - bottom) * scale) + 4,
    projection: {
      type: 'identity', reflectY: true, scale,
      translate: [2 - left * scale, 2 + top * scale],
    },
  };
}

function linkedNeighborhoodSpec(width, {rows, selection, mapName, pointsName, mapPanel, scatterPanel}) {
  const spacing = 24;
  const stacked = width < 670;
  const panelWidth = stacked ? width : Math.floor((width - spacing) / 2);
  const map = mapPanel(panelWidth);
  const scatter = scatterPanel(panelWidth, stacked ? 310 : map.height);
  return {
    $schema: 'https://vega.github.io/schema/vega-lite/v6.json',
    data: {values: rows},
    padding: 0,
    spacing,
    resolve: {scale: {color: 'independent'}},
    ...(stacked ? {vconcat: [map, scatter]} : {hconcat: [map, scatter]}),
    params: [{
      name: selection,
      select: {type: 'point', fields: ['buurtcode'], toggle: false, clear: 'dblclick'},
      views: [mapName, pointsName],
    }],
    config: {
      font: 'system-ui, sans-serif',
      view: {stroke: null},
      title: {anchor: 'start', fontSize: 15, offset: 14},
      axis: {labelFontSize: 12, titleFontSize: 13, gridColor: '#ededed', domainColor: '#c8c8c8', tickColor: '#c8c8c8'},
      legend: {labelFontSize: 11},
    },
  };
}

function mountLinkedNeighborhoodChart({buildSpec, selection, mapName, rows, selectionLabel, optionsControl}) {
  const chart = document.getElementById('chart');
  const clear = document.getElementById('reset');
  const summary = document.getElementById('selection-summary');
  const status = document.getElementById('status');
  const main = document.querySelector('main');
  const rowByCode = new Map(rows.map(row => [row.buurtcode, row]));
  const selectionStore = selection + '_store';
  let view;
  let selectedCode;
  let lastWidth = 0;
  let queue = Promise.resolve();

  function resizeFrame() {
    if (window.parent === window) return;
    const origin = location.protocol === 'file:' ? '*' : location.origin;
    const height = Math.ceil(main.getBoundingClientRect().height);
    window.parent.postMessage({type: 'amsterdam-explorer-height', height}, origin);
  }

  function updateSelection(currentView) {
    if (view !== currentView) return;
    selectedCode = view.data(selectionStore)[0]?.values[0];
    const row = rowByCode.get(selectedCode);
    summary.textContent = row ? row.buurtnaam + ' · ' + selectionLabel(row) : 'All neighborhoods';
    summary.toggleAttribute('data-selected', Boolean(row));
    resizeFrame();
  }

  function render() {
    queue = queue.then(async () => {
      view?.finalize();
      const current = await vegaEmbed(chart, buildSpec(lastWidth), {actions: false, renderer: 'svg'});
      const currentView = current.view;
      view = currentView;
      currentView.addSignalListener(selection, () => currentView.runAfter(() => updateSelection(currentView)));
      if (selectedCode) {
        await currentView.change(selectionStore, vega.changeset().insert({
          unit: mapName, fields: [{type: 'E', field: 'buurtcode'}], values: [selectedCode],
        })).runAsync();
      }
      status.hidden = true;
      updateSelection(currentView);
    }).catch(error => {
      status.textContent = 'The interactive dashboard could not load. Please reload this page.';
      status.hidden = false;
      console.error(error);
      resizeFrame();
    });
  }

  optionsControl?.addEventListener('change', () => {
    if (lastWidth) render();
  });
  clear.addEventListener('click', () => {
    queue = queue.then(async () => {
      if (!view) return;
      await view.change(selectionStore, vega.changeset().remove(() => true)).runAsync();
      updateSelection(view);
    });
  });
  new ResizeObserver(() => {
    const width = Math.floor(chart.clientWidth);
    if (width > 0 && width !== lastWidth) {
      lastWidth = width;
      render();
    }
    resizeFrame();
  }).observe(main);
}
