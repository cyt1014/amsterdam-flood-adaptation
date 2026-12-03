const {labels, counts, viewBox, neighborhoods} = integratedPriorityData;
const priorityTypes = ['integrated', 'exposure', 'hazard'];
const pageSize = 10;
const priorities = priorityTypes.flatMap(type => neighborhoods
  .filter(row => row.classification === type)
  .sort((a, b) => a.name.localeCompare(b.name, 'en')));
const records = new Map(neighborhoods.map(row => [row.code, row]));
const filter = document.getElementById('priority-filter');
const map = document.getElementById('priority-map');
const table = document.querySelector('#priority-table tbody');
const indicatorLabels = [...document.querySelectorAll('#priority-table thead th')].slice(1)
  .map(heading => heading.textContent.trim());
const selectionStatus = document.getElementById('neighborhood-selection');
const pinnedNote = document.getElementById('pinned-note');
const tableRange = document.getElementById('table-range');
const clear = document.getElementById('clear-neighborhood');
const previous = document.getElementById('previous-neighborhoods');
const next = document.getElementById('next-neighborhoods');
const main = document.querySelector('main');
const svgNs = 'http://www.w3.org/2000/svg';
const integer = new Intl.NumberFormat('en-US');
let page = 0;
let selected = null;

function element(tag, content) {
  const node = document.createElement(tag);
  if (content !== undefined) node.textContent = content;
  return node;
}

function categoryDot() {
  const dot = element('span');
  dot.className = 'integrated-dot';
  dot.setAttribute('aria-hidden', 'true');
  return dot;
}

function showCounts() {
  const cards = document.getElementById('priority-counts');
  const legend = document.getElementById('priority-map-key');
  for (const [type, label] of Object.entries(labels)) {
    if (priorityTypes.includes(type)) {
      const card = element('div');
      card.dataset.category = type;
      card.append(element('dt', label), element('dd', counts[type]));
      cards.append(card);
    }
    const item = element('li');
    item.dataset.category = type;
    item.append(categoryDot(), label);
    legend.append(item);
  }
  filter.add(new Option('All ' + priorities.length + ' priority neighborhoods', 'all'));
  for (const type of priorityTypes) filter.add(new Option(labels[type], type));
}

function matchingRows() {
  return filter.value === 'all' ? priorities : priorities.filter(row => row.classification === filter.value);
}

function metric(value, format) {
  return value === null ? '—' : format(value);
}

function renderTableRow(row, pinned = false) {
  const tr = element('tr');
  tr.setAttribute('role', 'row');
  tr.dataset.category = row.classification;
  tr.toggleAttribute('data-selected', row === selected);
  tr.toggleAttribute('data-pinned', pinned);
  const nameCell = element('th');
  nameCell.scope = 'row';
  nameCell.setAttribute('role', 'rowheader');
  const button = element('button');
  button.type = 'button';
  button.className = 'integrated-neighborhood';
  button.dataset.code = row.code;
  button.setAttribute('aria-pressed', String(row === selected));
  button.append(categoryDot(), element('span', row.name));
  nameCell.append(button);
  tr.append(nameCell);
  const indicators = [
    metric(row.fhi, n => n.toFixed(3)),
    metric(row.exposureRate, n => n.toFixed(2) + '%'),
    metric(row.exposedCount, n => integer.format(n)),
    metric(row.svi, n => n.toFixed(3)),
    row.sviClass ?? '—',
  ];
  for (const [index, value] of indicators.entries()) {
    const td = element('td', value);
    td.setAttribute('role', 'cell');
    td.dataset.label = indicatorLabels[index];
    if (value === '—') td.setAttribute('aria-label', 'Unavailable');
    tr.append(td);
  }
  return tr;
}

function makeMap() {
  map.setAttribute('viewBox', viewBox.join(' '));
  map.setAttribute('tabindex', '0');
  map.setAttribute('aria-description', 'Use the arrow keys to browse neighborhoods, or select a name in the table.');
  const polygons = new Map();
  for (const row of neighborhoods) {
    const path = document.createElementNS(svgNs, 'path');
    const title = document.createElementNS(svgNs, 'title');
    title.textContent = row.name + ' · ' + labels[row.classification];
    path.setAttribute('d', row.path);
    path.setAttribute('fill-rule', 'evenodd');
    path.dataset.code = row.code;
    path.dataset.category = row.classification;
    path.append(title);
    map.append(path);
    polygons.set(row.code, path);
  }
  const outline = document.createElementNS(svgNs, 'path');
  outline.setAttribute('class', 'integrated-map-selection');
  outline.setAttribute('aria-hidden', 'true');
  map.append(outline);
  return {polygons, outline};
}

function selectedText(row) {
  const classification = row.name + ' · ' + labels[row.classification];
  if (row.classification !== 'incomplete') return classification;
  const details = [];
  if (row.physicalClass) details.push(row.physicalClass);
  if (row.svi === null) details.push('SVI unavailable');
  if (row.exposureRate === null) details.push('Exposure rate unavailable');
  if (row.fhi === null) details.push('FHI unavailable');
  return [classification, ...details].join(' · ');
}

function render() {
  const matching = matchingRows();
  const start = page * pageSize;
  const visibleRows = matching.slice(start, start + pageSize).map(row => renderTableRow(row));
  const pinned = selected && !matching.includes(selected);
  if (pinned) visibleRows.unshift(renderTableRow(selected, true));
  table.replaceChildren(...visibleRows);
  pinnedNote.hidden = !pinned;
  previous.disabled = page === 0;
  next.disabled = start + pageSize >= matching.length;
  tableRange.textContent = (start + 1) + '–' + Math.min(start + pageSize, matching.length) + ' of ' + matching.length;
  selectionStatus.textContent = selected ? selectedText(selected) : 'No neighborhood selected';
  clear.disabled = !selected;
  outline.setAttribute('d', selected?.path ?? '');
  for (const row of priorities) {
    polygons.get(row.code).toggleAttribute('data-muted',
      row !== selected && filter.value !== 'all' && row.classification !== filter.value);
  }
}

function selectNeighborhood(row, focusRow = false) {
  selected = row;
  const index = matchingRows().indexOf(row);
  if (index >= 0) page = Math.floor(index / pageSize);
  render();
  if (focusRow) table.querySelector('button[aria-pressed="true"]')?.focus({preventScroll: true});
}

showCounts();
const {polygons, outline} = makeMap();
filter.addEventListener('change', () => {
  page = 0;
  if (selected && !matchingRows().includes(selected)) selected = null;
  render();
});
clear.addEventListener('click', () => selectNeighborhood(null));
previous.addEventListener('click', () => { page--; render(); });
next.addEventListener('click', () => { page++; render(); });
map.addEventListener('click', event => {
  const path = event.target.closest('path[data-code]');
  if (path) selectNeighborhood(records.get(path.dataset.code));
});
map.addEventListener('keydown', event => {
  const direction = {ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1}[event.key];
  if (!direction) return;
  event.preventDefault();
  const index = selected ? neighborhoods.indexOf(selected) : direction > 0 ? -1 : 0;
  selectNeighborhood(neighborhoods[(index + direction + neighborhoods.length) % neighborhoods.length]);
});
table.addEventListener('click', event => {
  const button = event.target.closest('button[data-code]');
  if (button) selectNeighborhood(records.get(button.dataset.code), true);
});
function reportHeight() {
  if (window.parent === window) return;
  const origin = location.protocol === 'file:' ? '*' : location.origin;
  window.parent.postMessage({type: 'amsterdam-explorer-height', height: main.offsetHeight}, origin);
}
window.addEventListener('message', event => {
  const parentOrigin = location.protocol === 'file:' ? 'null' : location.origin;
  if (event.source === window.parent && event.origin === parentOrigin && event.data?.type === 'amsterdam-explorer-measure') {
    reportHeight();
  }
});
new ResizeObserver(reportHeight).observe(main);
render();
