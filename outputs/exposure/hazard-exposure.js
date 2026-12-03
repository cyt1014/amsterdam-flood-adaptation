const {neighborhoods, thresholds, colors, bounds, summary} = hazardExposureData;
const selection = 'hazard_exposure_selection';
const mapName = 'hazard_exposure_map';
const pointsName = 'hazard_exposure_points';
const overlap = 'High Hazard and Exposure';
const incomplete = 'Incomplete Assessment';
const other = 'Other Assessed';
const boundary = '#9a9ca2';
const accent = getComputedStyle(document.body).getPropertyValue('--chapter-accent').trim();

document.getElementById('both-p80').textContent = summary.both;
document.getElementById('pearson').textContent = summary.pearson.toFixed(3);
document.getElementById('spearman').textContent = summary.spearman.toFixed(3);
document.getElementById('sample-size').textContent = summary.sampleSize;

const rows = neighborhoods.map(row => {
  const fhi = row.flood_hazard_index === null ? 'Unavailable' : row.flood_hazard_index.toFixed(4);
  const rate = row.exposure_rate_lower === null ? 'Unavailable' : row.exposure_rate_lower.toFixed(2) + '%';
  const description = [row.buurtnaam, row.category, 'Flood Hazard Index: ' + fhi,
    'High exposure rate: ' + rate].join('. ');
  const displayCategory = row.category === overlap || row.category === incomplete ? row.category : other;
  return {...row, displayCategory, fhi, rate, description};
});
const selected = {param: selection, empty: false};
const opacity = {condition: {param: selection, value: 1}, value: 0.3};
const pointColor = {
  field: 'displayCategory', type: 'nominal',
  scale: {domain: [overlap, other, incomplete], range: [accent, colors[other], colors[incomplete]]},
};
const markDetails = {
  description: {field: 'description', type: 'nominal'},
  tooltip: [
    {field: 'buurtnaam', type: 'nominal', title: 'Neighborhood'},
    {field: 'fhi', type: 'nominal', title: 'Flood Hazard Index'},
    {field: 'rate', type: 'nominal', title: 'High exposure rate'},
    {field: 'category', type: 'nominal', title: 'Classification'},
  ],
};

function mapPanel(width) {
  return {
    name: mapName,
    title: width < 330 ? ['Hazard and Exposure', 'by Neighborhood'] : 'Hazard and Exposure by Neighborhood',
    ...projectedNeighborhoodMap(bounds, width),
    mark: {type: 'geoshape', cursor: 'pointer'},
    encoding: {
      shape: {field: 'geometry', type: 'geojson'},
      color: {
        ...pointColor,
        legend: {
          title: null, orient: 'bottom', direction: 'horizontal',
          columns: width < 420 ? 1 : 3,
          labelLimit: 220, symbolType: 'square', symbolStrokeColor: boundary, symbolStrokeWidth: 0.4,
        },
      },
      stroke: {condition: {...selected, value: accent}, value: boundary},
      strokeWidth: {condition: {...selected, value: 2}, value: 0.35},
      order: {condition: {...selected, value: 1}, value: 0},
      opacity, ...markDetails,
    },
  };
}

function scatterPanel(width, height) {
  const axisGutter = 58;
  const x = {
    type: 'quantitative', title: 'Flood Hazard Index (FHI)',
    scale: {domain: [0, 1], range: [axisGutter, width - 17], nice: false},
    axis: {values: [0, 0.2, 0.4, 0.6, 0.8, 1], grid: false},
  };
  const y = {
    type: 'quantitative', title: 'High Exposure Rate (%)',
    scale: {domain: [0, 100], nice: false},
    axis: {offset: -axisGutter, values: [0, 20, 40, 60, 80, 100], format: '.0f'},
  };
  const xAt = datum => ({...x, datum});
  const yAt = datum => ({...y, datum});
  const single = {values: [{}]};
  const guides = {type: 'rule', stroke: '#6c6d77', strokeDash: [5, 4], strokeWidth: 1};
  const annotation = {type: 'text', fontSize: 10, color: '#454651'};
  return {
    title: width < 330 ? ['Flood Hazard Index', 'and High Exposure Rate'] : 'Flood Hazard Index and High Exposure Rate',
    width,
    height,
    layer: [
      {
        data: single, mark: guides,
        encoding: {x: xAt(thresholds.hazard), y: yAt(0), y2: {datum: 100}},
      },
      {
        data: single, mark: guides,
        encoding: {x: xAt(0), x2: {datum: 1}, y: yAt(thresholds.exposure)},
      },
      {
        name: pointsName,
        transform: [{filter: {not: {field: 'category', equal: incomplete}}}],
        mark: {type: 'circle', cursor: 'pointer'},
        encoding: {
          x: {...x, field: 'flood_hazard_index'},
          y: {...y, field: 'exposure_rate_lower'},
          color: {...pointColor, legend: null},
          stroke: {condition: {...selected, value: accent}, value: '#676776'},
          strokeWidth: {condition: {...selected, value: 2}, value: 0.38},
          size: {condition: [
            {...selected, value: 105},
            {test: "datum.category === 'High Hazard and Exposure'", value: 54},
          ], value: 33},
          order: {condition: [
            {...selected, value: 3},
            {test: "datum.category === 'High Hazard and Exposure'", value: 2},
          ], value: 0},
          opacity, ...markDetails,
        },
      },
      {
        name: 'comparison_quadrant',
        data: single,
        mark: {...annotation, color: accent, align: 'left', baseline: 'top', lineBreak: '|', lineHeight: 12},
        encoding: {
          x: xAt(thresholds.hazard + 0.036), y: yAt(83),
          text: {value: width < 400 ? 'High Hazard|and Exposure' : overlap},
        },
      },
      {
        name: 'comparison_threshold',
        data: single, mark: {...annotation, align: 'left', baseline: 'top', dx: 5, dy: 4},
        encoding: {
          x: xAt(thresholds.hazard), y: yAt(100),
          text: {value: 'FHI P80 · ' + thresholds.hazard.toFixed(5)},
        },
      },
      {
        name: 'comparison_exposure_threshold',
        data: single, mark: {...annotation, align: 'right', baseline: 'bottom', dx: -4, dy: -4},
        encoding: {
          x: xAt(1), y: yAt(thresholds.exposure),
          text: {value: 'Exposure P80 · ' + thresholds.exposure.toFixed(2) + '%'},
        },
      },
    ],
  };
}

mountLinkedNeighborhoodChart({
  buildSpec: width => linkedNeighborhoodSpec(width, {rows, selection, mapName, pointsName, mapPanel, scatterPanel}),
  rows, mapName, selection, selectionLabel: row => row.category,
});
