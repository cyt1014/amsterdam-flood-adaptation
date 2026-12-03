const main = document.querySelector('main');
const map = document.querySelector('#vis');
const saved = JSON.parse(document.querySelector('#single-map-spec').textContent);
let lastWidth = 0;
let active;
let queue = Promise.resolve();

function sendHeight() {
  if (window.parent === window) return;
  const targetOrigin = location.protocol === 'file:' ? '*' : location.origin;
  window.parent.postMessage({
    type: 'amsterdam-single-map-height',
    height: Math.ceil(main.getBoundingClientRect().height)
  }, targetOrigin);
}

function renderMap() {
  const available = Math.floor(main.clientWidth);
  if (available === lastWidth || available < 100) return;
  lastWidth = available;
  queue = queue.then(async () => {
    const spec = structuredClone(saved);
    const hasLegend = spec.encoding.color.legend !== null;
    const compact = available < 560;
    const legendWidth = hasLegend && !compact ? 135 : 0;
    const desiredWidth = compact ? available : Math.floor(available * 0.8);
    spec.width = Math.min(available - legendWidth - 12, desiredWidth);
    spec.height = Math.round(spec.width * 0.67);

    if (hasLegend) {
      const legend = spec.config.legend ??= {};
      legend.orient = compact ? 'bottom' : 'right';
      legend.direction = compact ? 'horizontal' : 'vertical';
      legend.offset = 8;
      legend.gradientLength = compact ? Math.min(240, available - 55) : Math.min(220, Math.round(spec.height * 0.4));
    }

    active?.finalize();
    active = await vegaEmbed(map, spec, {actions: false, renderer: 'svg'});
    sendHeight();
  }).catch(error => {
    document.querySelector('#map-error').hidden = false;
    console.error(error);
    sendHeight();
  });
}

new ResizeObserver(() => { renderMap(); sendHeight(); }).observe(main);
renderMap();
