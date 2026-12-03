
window.addEventListener('message', event => {
  if (event.data?.type !== 'amsterdam-explorer-height') return;
  const height = event.data.height;
  if (!Number.isFinite(height) || height < 100 || height > 4000) return;
  for (const frame of document.querySelectorAll('.chapter-explorer')) {
    if (frame.contentWindow !== event.source) continue;
    const localDashboard = location.protocol === 'file:' && event.origin === 'null' &&
      frame.matches('.exposure-dashboard, .svi-dashboard, .hazard-exposure-dashboard, .physical-priority-dashboard, .equity-priority-dashboard, .integrated-priority-dashboard') &&
      frame.src.startsWith('file:');
    if (event.origin === location.origin || localDashboard) {
      frame.style.height = Math.ceil(height + 2) + 'px';
    }
  }
});

for (const frame of document.querySelectorAll('.integrated-priority-dashboard')) {
  const requestHeight = () => frame.contentWindow?.postMessage(
    {type: 'amsterdam-explorer-measure'}, location.protocol === 'file:' ? '*' : location.origin
  );
  frame.addEventListener('load', requestHeight);
  requestHeight();
}
