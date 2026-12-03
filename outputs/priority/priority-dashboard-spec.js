function createPriorityDashboard(data, {selection, mapName, pointsName, accent, equityMode = false}) {
  const {neighborhoods, thresholds, colors, bounds} = data;
  const selected = {param: selection, empty: false};
  const numbers = new Intl.NumberFormat('en-US');
  const priorityLabel = equityMode ? 'Social Equity Priority' : 'Physical Priority';
  const otherLabel = 'Other Assessed';
  const unavailableLabel = 'Screen Unavailable';
  const physicalOnlyLabel = 'Physical Priority Only';
  const historicOnlyLabel = 'Historic Focus Only';
  const overlapLabel = 'Physical Priority + Historic Focus';
  const baselinePalette = {
    [priorityLabel]: colors.priority,
    [otherLabel]: colors.other,
    [unavailableLabel]: colors.unavailable,
  };
  const historicPalette = {
    [physicalOnlyLabel]: colors.priority,
    [historicOnlyLabel]: colors.historic,
    [overlapLabel]: colors.overlap,
    [otherLabel]: colors.other,
    [unavailableLabel]: colors.unavailable,
  };
  const rows = neighborhoods.map(row => {
    const category = !row.assessed ? unavailableLabel : row.priority ? priorityLabel : otherLabel;
    const eligibleLabel = numbers.format(row.eligible_count);
    const hasExposure = equityMode ? row.exposure_available : row.assessed;
    const countLabel = hasExposure ? numbers.format(row.high_exposure_count) : 'Not assessed';
    const rateLabel = hasExposure ? row.exposure_rate_lower.toFixed(2) + '%' : 'Not assessed';
    if (equityMode) {
      const sviLabel = row.svi === null ? 'Not assessed' : row.svi.toFixed(4);
      const assessment = !row.assessed ? 'Screen unavailable' : row.priority
        ? 'Meets both criteria' : 'Does not meet both criteria';
      const description = [
        row.buurtnaam, 'High exposure rate: ' + rateLabel, 'SVI: ' + sviLabel,
        'SVI level: ' + row.svi_class, priorityLabel + ': ' + assessment,
      ].join('. ');
      return {...row, category, assessment, eligibleLabel, countLabel, rateLabel, sviLabel, description};
    }
    const historicCategory = row.historic_focus
      ? (row.priority ? overlapLabel : historicOnlyLabel)
      : (row.priority ? physicalOnlyLabel : category);
    const assessment = !row.assessed ? 'Screen unavailable' : row.priority ? 'Meets both P80 cutoffs' : 'Does not meet both P80 cutoffs';
    const historicStock = row.pre_1900_count === null ? 'Unavailable' : numbers.format(row.pre_1900_count);
    const historicCount = row.pre_1900_exposure_rate !== null || row.pre_1900_count === 0
      ? numbers.format(row.exposed_pre_1900) : 'Not assessed';
    const historicRate = row.pre_1900_exposure_rate === null
      ? 'Not assessed' : row.pre_1900_exposure_rate.toFixed(2) + '%';
    const description = [
      row.buurtnaam, 'Eligible buildings: ' + eligibleLabel, 'Highly exposed buildings: ' + countLabel,
      'High exposure rate: ' + rateLabel, 'Physical priority: ' + assessment,
    ].join('. ');
    const historicDescription = [
      description, 'Pre-1900 buildings: ' + historicStock, 'Highly exposed pre-1900 buildings: ' + historicCount,
      'Pre-1900 high-exposure rate: ' + historicRate, historicCategory,
    ].join('. ');
    return {...row, category, historicCategory, assessment, eligibleLabel, countLabel, rateLabel,
      historicStock, historicCount, historicRate, description, historicDescription};
  });
  const maximumY = equityMode ? 0.6 : Math.ceil(Math.max(...rows.map(row => row.high_exposure_count)) / 50) * 50;
  const tooltip = [
    {field: 'buurtnaam', type: 'nominal', title: 'Neighborhood'},
    {field: 'eligibleLabel', type: 'nominal', title: 'Eligible buildings'},
    {field: 'countLabel', type: 'nominal', title: 'Highly exposed buildings'},
    {field: 'rateLabel', type: 'nominal', title: 'High exposure rate'},
    ...(equityMode ? [
      {field: 'sviLabel', type: 'nominal', title: 'Social Vulnerability Index'},
      {field: 'svi_class', type: 'nominal', title: 'SVI level'},
      {field: 'assessment', type: 'nominal', title: 'Social equity priority'},
    ] : [
      {field: 'assessment', type: 'nominal', title: 'Physical priority'},
      {field: 'historicStock', type: 'nominal', title: 'Pre-1900 buildings'},
      {field: 'historicCount', type: 'nominal', title: 'Highly exposed pre-1900 buildings'},
      {field: 'historicRate', type: 'nominal', title: 'Pre-1900 high-exposure rate'},
    ]),
  ];
  const opacity = {condition: {param: selection, value: 1}, value: 0.3};


  function categoryColor(showHistoric, otherColor) {
    const palette = showHistoric ? historicPalette : baselinePalette;
    const domain = Object.keys(palette);
    return {
      field: showHistoric ? 'historicCategory' : 'category', type: 'nominal',
      scale: {domain, range: domain.map(label => label === otherLabel ? otherColor : palette[label])},
    };
  }

  function markDetails(showHistoric) {
    return {
      tooltip,
      description: {field: showHistoric ? 'historicDescription' : 'description', type: 'nominal'},
    };
  }

  function mapPanel(width, showHistoric) {
    return {
      name: mapName,
      title: equityMode ? 'Social Equity Priorities' : 'Building Protection Priorities',
      ...projectedNeighborhoodMap(bounds, width),
      mark: {type: 'geoshape', cursor: 'pointer'},
      encoding: {
        shape: {field: 'geometry', type: 'geojson'},
        color: {
          ...categoryColor(showHistoric, colors.other),
          legend: {
            title: null, orient: 'bottom', direction: 'horizontal',
            columns: showHistoric ? (width < 430 ? 1 : 2) : (width < 385 ? 2 : 3),
            labelLimit: 240,
            symbolType: 'square', symbolStrokeColor: colors.boundary, symbolStrokeWidth: 0.4,
          },
        },
        stroke: {condition: {...selected, value: accent}, value: colors.boundary},
        strokeWidth: {condition: {...selected, value: 2}, value: 0.35},
        order: {condition: {...selected, value: 1}, value: 0},
        opacity, ...markDetails(showHistoric),
      },
    };
  }

  function scatterPanel(width, height, showHistoric) {
    const axisGutter = 57;
    const x = {
      type: 'quantitative', title: 'High Exposure Rate (%)',
      scale: {domain: [0, 100], range: [axisGutter, width - 17], nice: false},
      axis: {values: [0, 20, 40, 60, 80, 100], grid: false},
    };
    const y = {
      type: 'quantitative', title: equityMode ? 'Social Vulnerability Index' : 'Highly Exposed Buildings',
      scale: {domain: [0, maximumY], nice: false},
      axis: {offset: -axisGutter, tickCount: 6, format: equityMode ? '.2f' : ',.0f'},
    };
    const xAt = datum => ({...x, datum});
    const yAt = datum => ({...y, datum});
    const guides = {type: 'rule', stroke: '#666', strokeDash: [5, 4], strokeWidth: 1};
    const single = {values: [{}]};
    const annotation = {type: 'text', fontSize: 11, color: '#444'};
    const yCutoff = equityMode ? thresholds.svi : thresholds.count;
    const yLabel = equityMode
      ? 'High SVI lower edge · ' + thresholds.svi.toFixed(3)
      : 'P80 count · ' + numbers.format(thresholds.count);
    return {
      title: equityMode ? 'Exposure Rate and Social Vulnerability' : 'Exposure Rate and Building Count',
      width,
      height,
      layer: [
        {
          data: single, mark: guides,
          encoding: {x: xAt(thresholds.rate), y: yAt(0), y2: {datum: maximumY}},
        },
        {
          data: single, mark: guides,
          encoding: {x: xAt(0), x2: {datum: 100}, y: yAt(yCutoff)},
        },
        {
          name: pointsName,
          transform: [{filter: 'datum.assessed'}],
          mark: {type: 'circle', cursor: 'pointer'},
          encoding: {
            x: {...x, field: 'exposure_rate_lower'},
            y: {...y, field: equityMode ? 'svi' : 'high_exposure_count'},
            color: {...categoryColor(showHistoric, '#C9C9C9'), legend: null},
            stroke: {condition: {...selected, value: accent}, value: '#949494'},
            strokeWidth: {condition: {...selected, value: 2}, value: 0.45},
            size: {condition: {...selected, value: 105}, value: 37},
            order: {condition: {...selected, value: 2}, value: 0},
            opacity, ...markDetails(showHistoric),
          },
        },
        {
          data: single, mark: {...annotation, align: 'left', baseline: 'top', dx: 6, dy: 3},
          encoding: {
            x: xAt(thresholds.rate), y: yAt(maximumY),
            text: {value: 'P80 rate · ' + thresholds.rate.toFixed(2) + '%'},
          },
        },
        {
          ...(equityMode ? {name: 'equity_svi_guide'} : {}),
          data: single, mark: {...annotation, align: 'right', baseline: 'bottom', dx: -5, dy: -4},
          encoding: {
            x: xAt(100), y: yAt(yCutoff),
            text: {value: yLabel},
          },
        },
      ],
    };
  }

  function buildSpec(width, showHistoric = false) {
    return linkedNeighborhoodSpec(width, {
      rows, selection, mapName, pointsName,
      mapPanel: panelWidth => mapPanel(panelWidth, showHistoric),
      scatterPanel: (panelWidth, height) => scatterPanel(panelWidth, height, showHistoric),
    });
  }

  return {
    rows,
    buildSpec,
    categoryColor,
    markDetails,
    selectionLabel: (row, showHistoric = false) => showHistoric ? row.historicCategory : row.assessment,
  };
}
