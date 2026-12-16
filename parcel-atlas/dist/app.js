'use strict';

const $ = id => document.getElementById(id);
const phases = [...document.querySelectorAll('.phase')];
const colors = ['#116961', '#a85176', '#5664aa', '#9c601e', '#39763f', '#a34b3d', '#8a53a0', '#22758c', '#646e30', '#9c4560', '#3667ab', '#935d45'];
const extent = L.latLngBounds([[12.76, 77.37], [13.20, 77.85]]);
const amount = new Intl.NumberFormat('en-IN', {style: 'currency', currency: 'INR', maximumFractionDigits: 2});
const decimal = new Intl.NumberFormat('en-IN', {maximumFractionDigits: 1});
const defaultReachKm = 5;
const money = value => amount.format(value);
const number = value => decimal.format(value);
const html = value => String(value ?? '').replace(/[&<>"']/g, key => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[key]));
const plural = (count, label) => count + ' ' + label + (count === 1 ? '' : 's');
const point = item => [item.lat, item.lon];
const emptyScenario = () => ({placement: null, demand: null, assignment: null, routing: null, evaluated: false});
let scenario = emptyScenario();
let opened = 1;
let busy = false;
let selectedRoute = null;
let manualAddress = null;
let overview = null;
let pickingWarehouses = false;
const warehousePins = [];
const warehousePinLimit = 24;

const map = L.map('map', {zoomControl: false, zoomSnap: 0.25, minZoom: 9, maxZoom: 18, preferCanvas: true});
map.fitBounds(extent, {padding: [16, 16], animate: false});
map.attributionControl.setPrefix(false);
map.attributionControl.addAttribution('<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>');
L.control.zoom({position: 'bottomright'}).addTo(map);
L.control.scale({imperial: false, position: 'bottomleft'}).addTo(map);

const streets = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {maxNativeZoom: 19});
const roads = L.layerGroup().addTo(map);
const placeLabels = L.layerGroup().addTo(map);
const zones = L.layerGroup().addTo(map);
const routeLines = L.layerGroup().addTo(map);
const orders = L.layerGroup().addTo(map);
const warehouses = L.layerGroup().addTo(map);
const draftWarehouses = L.layerGroup().addTo(map);
map.createPane('zonesPane').style.zIndex = 410;
map.createPane('routesPane').style.zIndex = 430;
map.createPane('ordersPane').style.zIndex = 440;

function addMapControl(position, className, content) {
  const control = L.control({position});
  control.onAdd = () => {
    const element = L.DomUtil.create('div', className);
    element.innerHTML = content;
    L.DomEvent.disableClickPropagation(element);
    L.DomEvent.disableScrollPropagation(element);
    return element;
  };
  control.addTo(map);
  return control.getContainer();
}

addMapControl('topright', 'map-controls',
  '<button type="button" id="fit-city" title="Fit the Bengaluru region">' + icon('fit') + ' City view</button>' +
  '<button type="button" id="fit-scenario" title="Fit the scenario" hidden>' + icon('layers') + ' Scenario</button>');
$('fit-city').onclick = () => map.fitBounds(extent, {padding: [14, 14], animate: false});
$('fit-scenario').onclick = () => {
  const points = [...(scenario.placement?.warehouses ?? []), ...(scenario.demand?.orders ?? [])].map(point);
  if (points.length) map.fitBounds(L.latLngBounds(points), {maxZoom: 15, padding: [38, 42], animate: false});
};
const toggles = addMapControl('topleft', 'map-controls map-layers',
  '<label hidden><input type="checkbox" id="show-zones" checked> Zones</label>' +
  '<label hidden><input type="checkbox" id="show-routes" checked> Routes</label>');
toggles.querySelectorAll('input').forEach(input => input.onchange = drawScenario);

function drawOverview() {
  roads.clearLayers();
  placeLabels.clearLayers();
  if (!overview || $('basemap').value !== 'overview') return;
  for (const [kind, points] of overview.areas ?? []) {
    const water = /water|lake|reservoir|river/i.test(kind);
    L.polygon(points, {
      interactive: false, opacity: 0.5, weight: 0.7, color: water ? '#8bbdbd' : '#a8b894',
      fillColor: water ? '#a6cfcc' : '#c5d8ab', fillOpacity: 0.62
    }).addTo(roads);
  }
  L.polyline(overview.roads, {interactive: false, color: '#9ea58f', weight: 2.0, opacity: 0.88}).addTo(roads);
  L.polyline(overview.roads, {interactive: false, color: '#fdfaf0', weight: 1.05, opacity: 0.95}).addTo(roads);
  drawPlaceLabels();
}

function drawPlaceLabels() {
  placeLabels.clearLayers();
  if (!overview || $('basemap').value !== 'overview') return;
  const size = map.getSize();
  const occupied = [];
  for (const [name, lat, lon] of overview.places) {
    const center = name.toLowerCase() === 'bengaluru';
    const p = map.latLngToContainerPoint([lat, lon]);
    const width = Math.max(40, name.length * (center ? 9 : 5.8));
    if (p.x < width / 2 || p.x > size.x - width / 2 || p.y < 19 || p.y > size.y - 19) continue;
    if (occupied.some(label => Math.abs(label.x - p.x) < (label.width + width) / 2 + 10 && Math.abs(label.y - p.y) < 22)) continue;
    occupied.push({x: p.x, y: p.y, width});
    L.marker([lat, lon], {
      interactive: false,
      zIndexOffset: -3000,
      icon: L.divIcon({className: center ? 'locality city-label' : 'locality', html: html(name), iconSize: [110, 16], iconAnchor: [55, 8]})
    }).addTo(placeLabels);
  }
}
map.on('moveend resize', drawPlaceLabels);
function styleMapZoom() {
  $('map').classList.toggle('city-zoom', map.getZoom() < 12);
}
map.on('zoomend', styleMapZoom);
styleMapZoom();

function mapNotice(message) {
  $('map-notice').textContent = message;
  $('map-notice').hidden = !message;
}

function drawWarehousePins() {
  draftWarehouses.clearLayers();
  if (pickingWarehouses) {
    L.rectangle(extent, {interactive: false, fill: false, color: '#80501e', dashArray: '5 6', weight: 1.5})
      .addTo(draftWarehouses);
  }
  warehousePins.forEach((pin, i) => {
    L.marker(pin, {
      interactive: false, keyboard: false, zIndexOffset: 500,
      icon: L.divIcon({className: 'warehouse-draft-pin', html: String(i + 1), iconSize: [25, 25], iconAnchor: [12, 12]})
    }).addTo(draftWarehouses);
  });
}

function refreshWarehousePicker() {
  const manualPlacement = $('mode').value === 'manual';
  const count = warehousePins.length;
  $('warehouse-count-field').hidden = manualPlacement;
  $('warehouse-count').disabled = manualPlacement;
  $('warehouse-picker').hidden = !manualPlacement;
  $('warehouse-pick-status').textContent = count + ' / ' + warehousePinLimit + ' pins selected.';
  $('pick-warehouses').setAttribute('aria-pressed', String(pickingWarehouses));
  $('pick-warehouses').textContent = pickingWarehouses ? 'Pause map picking' : 'Pick warehouse pins';
  $('undo-warehouse-pin').disabled = $('clear-warehouse-pins').disabled = !count;
  $('place-warehouses-label').textContent = manualPlacement ? 'Place selected warehouses' : 'Generate warehouses';
  $('place-warehouses').disabled = manualPlacement && !count;
}

function setWarehousePicking(active) {
  if (active === pickingWarehouses) return;
  pickingWarehouses = active;
  $('map').classList.toggle('picking', active);
  map.closePopup();
  mapNotice(active ? 'Click inside the outlined area to place warehouse pins. Press Esc to pause.' : '');
  drawWarehousePins();
  refreshWarehousePicker();
  drawScenario();
}

function updateWarehousePins() {
  drawWarehousePins();
  refreshWarehousePicker();
}

function addWarehousePin(location) {
  if (!extent.contains(location)) {
    mapNotice('Choose a warehouse pin inside the outlined Bengaluru area.');
    return;
  }
  if (warehousePins.length === warehousePinLimit) {
    mapNotice('24 pins selected. Undo or clear pins to choose other locations.');
    return;
  }
  warehousePins.push([location.lat, location.lng]);
  feedback(1, '');
  updateWarehousePins();
  mapNotice(plural(warehousePins.length, 'warehouse pin') + ' selected. Press Esc to pause, or use Place selected warehouses.');
}

$('basemap').onchange = () => {
  mapNotice('');
  if ($('basemap').value === 'streets') streets.addTo(map);
  else streets.remove();
  drawOverview();
};
streets.on('tileerror', () => {
  if ($('basemap').value === 'streets') mapNotice('Street tiles are unavailable. The offline overview remains available.');
});
streets.on('load', () => {
  if ($('basemap').value === 'streets' && map.hasLayer(streets) && streets.getContainer()?.querySelector('.leaflet-tile-loaded')) mapNotice('');
});
fetch('overview.json').then(response => {
  if (!response.ok) throw Error('Overview unavailable');
  return response.json();
}).then(data => {
  overview = data;
  drawOverview();
}).catch(() => {
  $('basemap').value = 'streets';
  $('basemap').onchange();
});
new ResizeObserver(() => map.invalidateSize()).observe($('map'));

function committedPhase() {
  return scenario.evaluated ? 5 : scenario.routing ? 4 : scenario.assignment ? 3 : scenario.demand ? 2 : scenario.placement ? 1 : 0;
}
const assigned = () => scenario.assignment?.assignments ?? [];
const active = () => scenario.assignment?.active ?? [];
const validAssignment = () => ['OPTIMAL', 'FEASIBLE'].includes(scenario.assignment?.status) && assigned().length === scenario.demand?.orders.length && active().length > 0;
const validRoutes = () => ['OPTIMAL', 'FEASIBLE'].includes(scenario.routing?.status) && scenario.routing.routes.length > 0;
const warehouseById = id => scenario.placement?.warehouses.find(site => site.id === id);
const orderById = id => scenario.demand?.orders.find(order => order.id === id);
const warehouseColor = id => colors[Math.max(0, active().indexOf(id)) % colors.length];

function convexHull(points) {
  const pointsSorted = points.slice().sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const turn = (a, b, c) => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
  function chain(source) {
    const edge = [];
    for (const pt of source) {
      while (edge.length > 1 && turn(edge.at(-2), edge.at(-1), pt) <= 0) edge.pop();
      edge.push(pt);
    }
    return edge.slice(0, -1);
  }
  return [...chain(pointsSorted), ...chain(pointsSorted.reverse())];
}

function warehouseZone(sites) {
  // A small visual margin keeps singleton and collinear assignments visible.
  const expanded = sites.flatMap(([lat, lon]) =>
    Array.from({length: 8}, (_, i) => [lat + 0.0014 * Math.sin(Math.PI * i / 4), lon + 0.00145 * Math.cos(Math.PI * i / 4)]));
  return convexHull(expanded);
}

function hoverLabel(marker, label, offset = -3) {
  marker.bindTooltip(html(label), {direction: 'top', offset: [0, offset], opacity: 1});
  return marker;
}

function sourceNote(site) {
  let link;
  try {
    const url = new URL(site.sourceUrl);
    if (url.protocol === 'https:') link = url.href;
  } catch {
    // Some synthetic or older records have no source URL.
  }
  if (!site.source) return '';
  return '<p>' + (link ? '<a target="_blank" rel="noopener" href="' + html(link) + '">' + html(site.source) + '</a>' : html(site.source)) + '</p>';
}

function drawScenario() {
  for (const layer of [zones, routeLines, orders, warehouses]) layer.clearLayers();
  const candidates = scenario.placement?.warehouses ?? [];
  const orderList = scenario.demand?.orders ?? [];
  const assignmentByOrder = new Map(assigned().map(row => [row.orderId, row.warehouseId]));
  const routeStops = new Map((scenario.routing?.routes ?? []).flatMap((route, i) => route.orderIds.map((id, stop) => [id, {i, stop}])));
  $('fit-scenario').hidden = !candidates.length;
  $('show-zones').parentElement.hidden = !active().length;
  $('show-routes').parentElement.hidden = !scenario.routing?.routes.length;

  for (const site of candidates) {
    const isActive = active().includes(site.id);
    const color = isActive ? warehouseColor(site.id) : '#254939';
    const served = orderList.filter(order => assignmentByOrder.get(order.id) === site.id);
    if (isActive && $('show-zones').checked && served.length) {
      const polygon = L.polygon(warehouseZone([point(site), ...served.map(point)]), {
        pane: 'zonesPane', interactive: !pickingWarehouses, color, weight: 1.3, dashArray: '5 4', opacity: 0.62, fillColor: color, fillOpacity: 0.16
      }).addTo(zones);
      hoverLabel(polygon, site.name + ' · ' + plural(served.length, 'assigned order'));
    }
    const marker = L.marker(point(site), {
      interactive: !pickingWarehouses,
      keyboard: !pickingWarehouses,
      icon: L.divIcon({
        className: 'warehouse-pin',
        html: '<span class="' + (isActive ? 'active' : '') + '" style="--pin:' + color + '">' + icon('hub') + '</span>',
        iconSize: [30, 30], iconAnchor: [15, 15]
      }),
      title: site.name, alt: site.name, zIndexOffset: 50
    }).addTo(warehouses);
    hoverLabel(marker, site.id + ' · ' + site.name, -12).bindPopup(
      '<strong>' + html(site.name) + '</strong><p>' + html(site.id) + ' · ' +
      (isActive ? plural(served.length, 'assigned order') : scenario.assignment ? 'Standby' : 'Candidate') +
      '</p>' + (Number.isFinite(site.capacity) ? '<p>' + number(site.capacity) + ' capacity units' + (site.booked ? ' · ' + site.booked + ' booked' : '') + '</p>' : '') +
      sourceNote(site));
  }

  if ($('show-routes').checked) {
    (scenario.routing?.routes ?? []).forEach((route, i) => {
      const focused = selectedRoute === i;
      const show = focused || selectedRoute === null;
      const pathStyle = {pane: 'routesPane', lineCap: 'round', lineJoin: 'round'};
      if (show) L.polyline(route.points, {...pathStyle, interactive: false, color: '#fff', weight: focused ? 9 : 6, opacity: 0.86}).addTo(routeLines);
      const line = L.polyline(route.points, {...pathStyle, interactive: !pickingWarehouses, color: warehouseColor(route.warehouseId), weight: focused ? 5 : 3, opacity: show ? 0.95 : 0.16}).addTo(routeLines);
      hoverLabel(line, 'Driver ' + (i + 1) + ' · ' + plural(route.orderIds.length, 'stop'));
      line.on('click', () => focusRoute(i, false));
    });
  }

  for (const order of orderList) {
    const owner = assignmentByOrder.get(order.id);
    const stop = routeStops.get(order.id);
    const onSelected = selectedRoute !== null && stop?.i === selectedRoute;
    const color = owner ? warehouseColor(owner) : '#bb571a';
    const tooltip = order.id + (stop ? ' · Driver ' + (stop.i + 1) + ', stop ' + (stop.stop + 1) : owner ? ' · ' + owner : '');
    const destination = order.clean || order.address || order.name;
    const popup = '<strong>' + html(order.id) + '</strong>' +
       (destination ? '<p>' + html(destination) + '</p>' : '') +
       '<p>' + (owner ? html(warehouseById(owner)?.name ?? owner) : 'Unassigned') +
       (order.units ? ' · Load ' + html(order.units) + ' units' : '') + '</p>';
    if (onSelected) {
      hoverLabel(L.marker(point(order), {interactive: !pickingWarehouses, keyboard: !pickingWarehouses, icon: L.divIcon({
        className: 'stop-pin', html: '<span style="--pin:' + color + '">' + (stop.stop + 1) + '</span>',
        iconSize: [23, 23], iconAnchor: [11, 11]
      }), title: tooltip, alt: tooltip, zIndexOffset: 25}).addTo(orders), tooltip, -8).bindPopup(popup);
    } else {
      hoverLabel(L.circleMarker(point(order), {
        pane: 'ordersPane', interactive: !pickingWarehouses, radius: owner ? 4.4 : 4.8, stroke: true, color: '#fffdfa', weight: 1.35, fillColor: color,
        opacity: selectedRoute === null ? 1 : 0.4, fillOpacity: selectedRoute === null ? 0.9 : 0.36
      }).addTo(orders), tooltip).bindPopup(popup);
    }
  }
}

function progress() {
  return [Boolean(scenario.placement), Boolean(scenario.demand), validAssignment(), validRoutes(), scenario.evaluated];
}

function refreshWorkflow() {
  const complete = progress();
  const unlocked = [true, complete[0], complete[1], complete[2], complete[3]];
  phases.forEach((phase, i) => {
    const expanded = opened === i + 1;
    const toggle = phase.querySelector('.phase-toggle');
    toggle.disabled = !unlocked[i] || busy;
    toggle.setAttribute('aria-expanded', String(expanded));
    phase.querySelector('.phase-body').hidden = !expanded;
    phase.querySelector('fieldset').disabled = busy;
    phase.querySelector('.phase-number').textContent = complete[i] ? '✓' : String(i + 1);
    phase.classList.toggle('done', complete[i]);
    phase.classList.toggle('current', expanded);
  });
  $('progress-count').textContent = complete.filter(Boolean).length + ' / 5';
  $('reset').hidden = !committedPhase();
  $('reset').disabled = busy;
  if (scenario.demand) {
    $('assignment-context').textContent = plural(scenario.demand.orders.length, 'order') + ' in the current wave';
  }
}

function feedback(phase, message, kind = '') {
  const node = document.querySelector('[data-feedback="' + phase + '"]');
  node.className = 'phase-feedback ' + kind;
  node.textContent = message;
}
function clearFeedback(from = 1) {
  for (let phase = from; phase <= 5; phase++) feedback(phase, '');
}
function announce(message) {
  $('announcement').textContent = message;
}
function openPhase(phase, focus = false) {
  if (phase !== 1 && pickingWarehouses) setWarehousePicking(false);
  opened = phase;
  refreshWorkflow();
  if (focus) phases[phase - 1].querySelector('.phase-toggle').focus({preventScroll: true});
}

function formValues(form) {
  const values = {};
  for (const input of form.elements) {
    if (!input.name || input.disabled) continue;
    values[input.name] = input.type === 'number' ? input.valueAsNumber : input.value;
  }
  return values;
}

async function post(payload, endpoint = 'planner') {
  const response = await fetch('/api/' + endpoint, {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)
  });
  const type = response.headers.get('Content-Type') || '';
  if (!type.includes('application/json')) throw Error('Start the local planner with python parcel-atlas/start.py to run this phase.');
  const body = await response.json();
  if (!response.ok || body.error) throw Error(body.error || 'The planner could not complete the request.');
  return body.result;
}

function stopPicking() {
  manualAddress = null;
  setWarehousePicking(false);
  $('map').classList.remove('picking');
  mapNotice('');
}

function clearDownstream(phase) {
  if (phase <= 1) {
    scenario.demand = null;
    warehousePins.length = 0;
    updateWarehousePins();
  }
  if (phase <= 2) scenario.assignment = null;
  if (phase <= 3) scenario.routing = null;
  if (phase <= 4) scenario.evaluated = false;
  selectedRoute = null;
  clearFeedback(phase + 1);
  stopPicking();
}

async function runPhase(phase, fields, {add = false, manual = null} = {}) {
  if (busy) return;
  if (phase === 5) {
    if (!validRoutes()) return;
    scenario.evaluated = true;
    render();
    $('result-summary').scrollIntoView({block: 'nearest'});
    return downloadReport();
  }
  const problem = {phase, ...fields};
  if (phase > 1) problem.warehouses = scenario.placement.warehouses;
  if (phase > 2) {
    const {orders: wave, minutes, traffic, reachKm = defaultReachKm} = scenario.demand;
    Object.assign(problem, {orders: wave, minutes, traffic, reachKm}, phase === 3 ? fields : {});
  }
  if (phase === 4) problem.assignment = scenario.assignment;
  if (add) {
    const {orders: wave, seed, minutes, traffic, reachKm = defaultReachKm} = scenario.demand;
    Object.assign(problem, {count: 1, start: wave.length, orders: wave, seed, minutes, traffic, reachKm});
    if (manual) problem.manual = manual;
  }
  const workingMessages = {
    1: fields.mode === 'manual' ? 'Finding road access for the selected pins…' : 'Choosing sites across Bengaluru…',
    2: 'Sampling deliveries on the road network…',
    3: 'Checking constraints and minimizing active warehouses…',
    4: 'Computing road paths and solving driver routes…'
  };
  busy = true;
  let fitGenerated = false;
  refreshWorkflow();
  feedback(phase, workingMessages[phase], 'working');
  announce(workingMessages[phase]);
  try {
    const result = await post(problem);
    clearDownstream(phase);
    if (phase === 1) {
      scenario.placement = {...fields, ...result};
      feedback(phase, plural(result.warehouses.length, 'candidate') + ' placed on the map.');
      opened = 2;
      fitGenerated = true;
    } else if (phase === 2) {
      scenario.demand = add ?
        {...scenario.demand, ...result, orders: [...scenario.demand.orders, ...result.orders]} :
        {...fields, ...result};
      if (!add) {
        $('solve-minutes').value = scenario.demand.minutes;
        $('solve-traffic').value = scenario.demand.traffic;
        $('solve-reach').value = defaultReachKm;
      }
      feedback(phase, plural(scenario.demand.orders.length, 'order') + ' ready for assignment.');
      opened = 3;
      fitGenerated = !add;
    } else if (phase === 3) {
      scenario.demand.minutes = problem.minutes;
      scenario.demand.traffic = problem.traffic;
      scenario.demand.reachKm = problem.reachKm;
      scenario.assignment = result;
      if (validAssignment()) {
        feedback(phase, plural(result.active.length, 'warehouse') + ' activated.');
        opened = 4;
      } else {
        feedback(phase, result.reason || 'The solver did not return a complete assignment.', 'error');
      }
    } else {
      scenario.routing = result;
      if (validRoutes()) {
        feedback(phase, plural(result.routes.length, 'driver route') + ' planned.');
        opened = 5;
      } else {
        feedback(phase, result.reason || 'The solver did not return feasible driver routes.', 'error');
      }
    }
    saveRevision();
    announce(document.querySelector('[data-feedback="' + phase + '"]').textContent);
  } catch (error) {
    feedback(phase, error.message, 'error');
    announce(error.message);
  } finally {
    busy = false;
    render();
    if (fitGenerated) $('fit-scenario').click();
    if (opened !== phase) openPhase(opened, true);
  }
}

phases.forEach((element, i) => {
  element.querySelector('.phase-toggle').onclick = () => openPhase(i + 1);
  element.querySelector('form').onsubmit = event => {
    event.preventDefault();
    const fields = formValues(event.currentTarget);
    if (i === 0 && fields.mode === 'manual') {
      if (!warehousePins.length) return;
      fields.pins = warehousePins.slice();
      setWarehousePicking(false);
    }
    runPhase(i + 1, fields);
  };
});
document.querySelectorAll('[data-seed]').forEach(button => button.onclick = () => {
  $(button.dataset.seed).value = crypto.getRandomValues(new Uint32Array(1))[0] % 2147483647;
});
for (const id of ['solve-minutes', 'solve-traffic', 'solve-reach', 'fuel', 'mileage', 'wages', 'site-cost']) {
  $(id).addEventListener('input', () => {
    const assignmentChanged = id.startsWith('solve-');
    if (assignmentChanged ? !scenario.assignment : !scenario.routing) return;
    clearDownstream(assignmentChanged ? 2 : 3);
    feedback(assignmentChanged ? 3 : 4, 'Settings changed. Run this phase to update the results.');
    render();
  });
}
const modes = {
  planned: 'Distribute candidate warehouses across major delivery corridors.',
  random: 'Pick seeded candidate sites with a minimum spacing.',
  instamart: 'A sample of up to 11 mapped pins, reported pins and approximate localities. Capacities are simulated.',
  manual: 'Pick up to 24 locations. Each pin snaps to an accessible road when you place the warehouses.'
};
$('mode').onchange = () => {
  const mode = $('mode').value;
  if (mode !== 'manual') {
    stopPicking();
    warehousePins.length = 0;
  }
  $('placement-help').textContent = modes[mode];
  const count = $('warehouse-count');
  count.max = mode === 'instamart' ? 11 : 24;
  if (count.valueAsNumber > Number(count.max)) count.value = count.max;
  updateWarehousePins();
};
$('pick-warehouses').onclick = () => {
  if (pickingWarehouses) {
    setWarehousePicking(false);
    return;
  }
  stopPicking();
  setWarehousePicking(true);
  $('map').scrollIntoView({block: 'center'});
  $('map').focus({preventScroll: true});
};
$('undo-warehouse-pin').onclick = () => {
  warehousePins.pop();
  feedback(1, '');
  updateWarehousePins();
};
$('clear-warehouse-pins').onclick = () => {
  warehousePins.length = 0;
  feedback(1, '');
  updateWarehousePins();
};
$('reset').onclick = () => {
  scenario = emptyScenario();
  clearDownstream(1);
  clearFeedback();
  opened = 1;
  render();
  $('fit-city').click();
  openPhase(1, true);
};

function statusBadge(result, purpose) {
  const labels = {OPTIMAL: 'Proven optimum', FEASIBLE: 'Best feasible found', INFEASIBLE: 'Infeasible', UNKNOWN: 'No result within limit'};
  const status = result.status;
  return '<div class="solver-caption"><span class="badge ' + (status === 'OPTIMAL' ? 'success' : status === 'FEASIBLE' ? 'limited' : 'failed') + '">' +
    html(labels[status] || status) + '</span>' +
    (Number.isFinite(result.bound) ? '<span>Lower bound ' + result.bound + ' ' + html(purpose) + '</span>' : '') +
    (Number.isFinite(result.elapsedSeconds) ? '<span>' + number(result.elapsedSeconds) + ' s run time</span>' : '') + '</div>';
}

function placementView() {
  const {warehouses: sites, seed, mode} = scenario.placement;
  return '<div class="result-section"><div class="result-heading"><div><h3>Warehouse candidates</h3><p>' +
    plural(sites.length, 'site') + ' · Placement seed ' + html(seed) +
    (mode === 'manual' ? ' · Picked on the map' : '') +
    (mode === 'instamart' ? ' · Approximate reported locations with simulated capacities' : '') + '</p></div></div>' +
    '<div class="warehouse-list">' + sites.map((site, i) => '<button type="button" class="site-button" data-site="' + i +
      '"><span class="site-icon">' + icon('hub') + '</span><span><strong>' + html(site.name) + '</strong><small>' + html(site.id) +
      ' · ' + (Number.isFinite(site.capacity) ? site.capacity - (site.booked || 0) + ' available units' : 'Candidate') + '</small></span>' +
      icon('arrow') + '</button>').join('') + '</div></div>';
}

function demandView() {
  const {orders: wave, seed, minutes, traffic} = scenario.demand;
  return '<div class="result-section"><div class="result-heading"><div><h3>Delivery wave</h3><p>' +
    plural(wave.length, 'order') + ' · Demand seed ' + html(seed) + ' · ' + html(minutes) + ' min · ' + html(traffic) + ' traffic</p></div>' +
    '<div class="inline-actions"><button type="button" class="secondary" id="append-order"' + (busy || wave.length >= 200 ? ' disabled' : '') + '>Add random order</button>' +
    '<button type="button" class="secondary" id="manual-order"' + (busy || wave.length >= 200 ? ' disabled' : '') + '>' + icon('pin') + ' Enter address</button></div></div>' +
    '<details><summary>View delivery stops</summary><div class="data-scroll"><table><thead><tr><th scope="col">Order</th><th scope="col">Location</th><th scope="col">Load</th><th scope="col">Handover</th></tr></thead><tbody>' +
    wave.map((order, i) => '<tr><th scope="row"><button class="table-link" type="button" data-order="' + i + '">' + html(order.id) + '</button></th><td>' +
      html(order.clean || order.address || order.name || point(order).map(value => value.toFixed(5)).join(', ')) + '</td><td>' + html(order.units ?? '—') +
      '</td><td>' + (order.service == null ? '—' : html(order.service) + ' s') + '</td></tr>').join('') + '</tbody></table></div></details></div>';
}

function assignmentView() {
  const assignment = scenario.assignment;
  const reach = scenario.demand.reachKm ?? defaultReachKm;
  const counts = new Map();
  assigned().forEach(row => counts.set(row.warehouseId, (counts.get(row.warehouseId) || 0) + 1));
  const labels = active().map(id => '<li><i style="--zone:' + warehouseColor(id) + '"></i><strong>' + html(warehouseById(id)?.name ?? id) +
    '</strong><span>' + plural(counts.get(id) ?? 0, 'order') + '</span></li>').join('');
  return '<div class="result-section"><div class="result-heading"><div><h3>Warehouse assignment</h3><p>' +
    plural(assigned().length, 'assigned order') + ' · ' + plural(active().length, 'active warehouse') + ' of ' +
    number(scenario.placement.warehouses.length) + ' candidates</p></div>' +
    statusBadge(assignment, 'warehouses') + '</div>' + (assignment.reason ? '<p class="message">' + html(assignment.reason) + '</p>' : '') +
    '<p class="fineprint" id="assignment-eligibility">' + html(scenario.demand.minutes) + ' min deadline · ' + html(reach) + ' km road reach' +
    (Number.isFinite(assignment.eligiblePairs) ? ' · ' + number(assignment.eligiblePairs) + ' eligible warehouse–order pairs' : '') + '</p>' +
    (Array.isArray(assignment.uncovered) && assignment.uncovered.length ? '<p class="message">Uncovered orders: ' + html(assignment.uncovered.join(', ')) + '</p>' : '') +
    (labels ? '<ul class="zone-list">' + labels + '</ul><p class="fineprint">Shaded zones enclose the assigned order pins. Road reach is enforced by the solver.</p>' : '') + '</div>';
}

function comparisonView() {
  const {baseline, optimized, assumptions, savings} = scenario.routing;
  const rows = [
    ['Driver trips', 'drivers', val => val],
    ['Round-trip distance', 'km', val => number(val) + ' km'],
    ['Operating time', 'minutes', val => number(val) + ' min'],
    ['Fuel cost', 'fuelCost', money],
    ['Driver cost', 'driverCost', money],
    ['Warehouse cost', 'warehouseCost', money],
    ['Estimated cost', 'cost', money]
  ];
  const percent = baseline.cost ? savings / baseline.cost * 100 : null;
  return '<div class="comparison"><div class="savings-panel"><span>Estimated delivery savings</span><strong>' + money(savings) +
    '</strong>' + (percent === null ? '' : '<small>' + number(percent) + '% of single-order trip cost</small>') +
    '</div><div class="data-scroll"><table class="comparison-table"><thead><tr><th scope="col">Measure</th><th scope="col">Single-order trips</th><th scope="col">Optimized routes</th></tr></thead><tbody>' +
    rows.map(([label, key, format]) => '<tr><th scope="row">' + label + '</th><td>' + html(format(baseline[key])) + '</td><td>' + html(format(optimized[key])) + '</td></tr>').join('') +
    '</tbody></table></div></div><p class="fineprint">Both plans cover the same orders from the assigned warehouses. Costs include dispatch, doorstep handover and return travel. Inputs were ' +
    money(assumptions.fuelPrice) + '/L fuel, ' + number(assumptions.mileage) + ' km/L, ' +
    money(assumptions.driverRate) + '/driver-hour and ' + money(assumptions.warehouseCost) + ' per active warehouse per wave.</p>';
}

function routeView() {
  const routing = scenario.routing;
  const plannedStops = routing.routes.reduce((count, route) => count + route.orderIds.length, 0);
  const latestHandover = Math.max(0, ...routing.routes.flatMap(route => route.etas));
  const details = routing.routes.map((route, i) => {
    const stops = route.orderIds.map((id, stop) => {
      const order = orderById(id);
      const destination = order?.clean || order?.address || order?.name;
      return '<li><span><strong>' + html(id) + '</strong>' + (destination ? ' · ' + html(destination) : '') + '</span><span>Handover at ' + number(route.etas[stop]) + ' min</span></li>';
    }).join('');
    return '<details class="route-detail" ' + (selectedRoute === i ? 'open' : '') + '><summary><i style="--route:' + warehouseColor(route.warehouseId) +
      '"></i><strong>Driver ' + (i + 1) + '</strong><span>' + html(warehouseById(route.warehouseId)?.name ?? route.warehouseId) + ' · ' +
      plural(route.orderIds.length, 'stop') + ' · ' + number(route.km) + ' km</span></summary><div><ol>' + stops +
      '</ol><p class="fineprint">Return to warehouse · ' + number(route.minutes) + ' min total</p><button class="secondary" type="button" data-route="' +
      i + '">' + icon('map') + ' Show on map</button></div></details>';
  }).join('');
  return '<div class="result-section"><div class="result-heading"><div><h3>Driver routes and cost comparison</h3><p>' +
    plural(routing.routes.length, 'route') + ' for the selected warehouse assignment</p></div>' +
    statusBadge(routing, 'drivers') + '</div>' + (routing.reason ? '<p class="message">' + html(routing.reason) + '</p>' : '') +
    (validRoutes() ? '<div class="evaluation-grid" id="delivery-outcome">' +
      '<div><span>Orders planned</span><strong>' + number(plannedStops) + ' / ' + number(scenario.demand.orders.length) + '</strong></div>' +
      '<div><span>Latest handover</span><strong>' + number(latestHandover) + ' min</strong></div>' +
      '<div><span>Delivery deadline</span><strong>' + number(scenario.demand.minutes) + ' min</strong></div></div>' +
      comparisonView() + '<div class="manifest-heading"><h4>Route manifest</h4><button class="secondary" id="all-routes" type="button"' +
      (selectedRoute === null ? ' hidden' : '') + '>Show all routes</button></div><div class="route-list">' + details + '</div>' : '') + '</div>';
}

function evaluationView() {
  const {assignment, routing, demand} = scenario;
  const alternatives = [['Nearest warehouse, single-order trips', routing.nearestBaseline], ['Nearest warehouse, consolidated trips', routing.nearestConsolidated]].filter(([, row]) => row);
  const benchmark = alternatives.length ? '<details><summary>Nearest-warehouse baselines</summary><div class="data-scroll"><table><thead><tr>' +
    '<th scope="col">Baseline</th><th scope="col">Orders covered</th><th scope="col">Drivers</th><th scope="col">Estimated cost</th></tr></thead><tbody>' +
    alternatives.map(([label, row]) => '<tr><th scope="row">' + label + '</th><td>' + number(row.served) + ' / ' + demand.orders.length + '</td><td>' +
      number(row.drivers) + '</td><td>' + money(row.cost) + '</td></tr>').join('') +
    '</tbody></table></div><p class="fineprint">Coverage may differ when orders are independently assigned to their nearest warehouse.</p></details>' : '';
  return '<div class="result-section"><div class="result-heading"><div><h3>Scenario evaluation</h3><p>' +
    plural(demand.orders.length, 'order') + ' covered by ' + plural(routing.routes.length, 'driver') + '</p></div>' +
    '<div class="inline-actions"><button type="button" class="primary" id="download-report">Download PDF report</button>' +
    '<button type="button" class="secondary" id="export-scenario">' + icon('layers') + ' Download scenario JSON</button></div></div>' +
    '<div class="evaluation-grid"><div><span>Warehouse solver</span><strong>' + html(assignment.status) + '</strong></div><div><span>Driver solver</span><strong>' +
    html(routing.status) + '</strong></div><div><span>Cost change</span><strong>' +
    money(routing.savings) + ' saved</strong></div></div>' + benchmark +
    '<p id="report-feedback" class="phase-feedback" role="status"></p>' +
    '<p class="fineprint">Use the JSON export to replay these inputs, assignments and road paths. <a href="evaluation.json">View the bundled benchmark results</a>.</p></div>';
}

function displayMetric(id, value) {
  $('metric-' + id).textContent = value ?? '—';
}
function render() {
  refreshWorkflow();
  drawScenario();
  displayMetric('candidates', scenario.placement?.warehouses.length);
  displayMetric('active', validAssignment() ? active().length : null);
  displayMetric('orders', scenario.demand?.orders.length);
  displayMetric('drivers', validRoutes() ? scenario.routing.routes.length : null);
  displayMetric('savings', validRoutes() ? money(scenario.routing.savings) : null);
  if (!scenario.placement) {
    $('result-summary').textContent = 'Waiting for a scenario';
    $('result-body').innerHTML = '<div class="empty"><span class="section-icon">' + icon('route') + '</span><strong>Start with warehouse placement</strong>' +
      '<p>Generated warehouses, orders, assignments, and driver routes appear here as you complete each phase.</p></div>';
    return;
  }
  $('result-summary').textContent = ['','Candidates ready','Demand ready','Warehouse solve complete','Routing solve complete','Evaluation ready'][committedPhase()];
  $('result-body').innerHTML = [
    scenario.evaluated && evaluationView(), scenario.routing && routeView(), scenario.assignment && assignmentView(),
    scenario.demand && demandView(), placementView()
  ].filter(Boolean).join('');
  document.querySelectorAll('[data-site]').forEach(button => button.onclick = () => {
    const site = scenario.placement.warehouses[Number(button.dataset.site)];
    map.setView(point(site), 13);
    $('map').scrollIntoView({block: 'center'});
  });
  document.querySelectorAll('[data-order]').forEach(button => button.onclick = () => {
    const order = scenario.demand.orders[Number(button.dataset.order)];
    map.setView(point(order), 15);
    $('map').scrollIntoView({block: 'center'});
  });
  document.querySelectorAll('[data-route]').forEach(button => button.onclick = () => focusRoute(Number(button.dataset.route), true));
  if ($('all-routes')) $('all-routes').onclick = () => {
    selectedRoute = null;
    drawScenario();
    $('all-routes').hidden = true;
  };
  if ($('append-order')) $('append-order').onclick = () => {
    openPhase(2);
    runPhase(2, {}, {add: true});
  };
  if ($('manual-order')) $('manual-order').onclick = openAddress;
  if ($('export-scenario')) $('export-scenario').onclick = downloadScenario;
  if ($('download-report')) $('download-report').onclick = downloadReport;
}

function focusRoute(i, scroll) {
  selectedRoute = i;
  $('show-routes').checked = true;
  drawScenario();
  if (scroll) {
    const bounds = L.latLngBounds(scenario.routing.routes[i].points);
    if (bounds.isValid()) map.fitBounds(bounds, {padding: [35, 35], maxZoom: 16});
    $('map').scrollIntoView({block: 'center'});
  }
  const manifest = document.querySelector('[data-route="' + i + '"]')?.closest('details');
  if (manifest) manifest.open = true;
  if ($('all-routes')) $('all-routes').hidden = false;
}


function showDialog(title, content) {
  $('dialog-title').textContent = title;
  $('dialog-content').innerHTML = content;
  if (!$('dialog').open) $('dialog').showModal();
}
$('close-dialog').onclick = () => $('dialog').close();

function openAddress() {
  if (busy) return;
  stopPicking();
  showDialog('Enter a delivery address',
    '<form id="address-form"><label for="address">Original address</label><textarea id="address" maxlength="500" rows="3" required placeholder="Flat 302, 2nd Main, Koramangala, Bengaluru"></textarea>' +
    '<button class="primary" type="submit">Review address</button></form><div id="address-review" role="status"></div>');
  $('address-form').onsubmit = async event => {
    event.preventDefault();
    const raw = $('address').value.trim();
    if (!raw) return;
    const button = event.currentTarget.querySelector('button');
    button.disabled = true;
    try {
      const review = await post({op: 'normalize', raw}, 'action');
      if (!$('address-review') || !$('dialog').open || $('address').value.trim() !== raw) return;
      $('address-review').innerHTML = '<h3>Standardized address</h3><p>' + html(review.clean) + '</p><p class="fineprint">' +
        html(review.warning) + '</p><button type="button" class="secondary" id="pick-pin">' + icon('pin') + ' Choose delivery pin</button>';
      $('pick-pin').onclick = () => {
        manualAddress = raw;
        $('dialog').close();
        $('map').classList.add('picking');
        mapNotice('Click the map to choose the delivery pin. Press Esc to cancel.');
        $('map').scrollIntoView({block: 'center'});
      };
    } catch (error) {
      if ($('address-review')) $('address-review').textContent = error.message;
    } finally {
      button.disabled = false;
    }
  };
  $('address').oninput = () => { $('address-review').textContent = ''; };
}

map.on('click', async event => {
  if (busy) return;
  if (pickingWarehouses) {
    addWarehousePin(event.latlng);
    return;
  }
  if (manualAddress === null) return;
  const raw = manualAddress;
  const {lat, lng} = event.latlng;
  const wave = scenario.demand;
  stopPicking();
  showDialog('Checking delivery pin', '<p id="pin-preview">Finding the nearest accessible street…</p>');
  const preview = $('pin-preview');
  try {
    const result = await post({
      phase: 2, warehouses: scenario.placement.warehouses, orders: wave.orders,
      minutes: wave.minutes, traffic: wave.traffic, reachKm: wave.reachKm ?? defaultReachKm, manual: [lat, lng, raw]
    });
    if (!preview.isConnected || !$('dialog').open || scenario.demand !== wave) return;
    const stop = result.orders[0];
    const metres = Math.round(event.latlng.distanceTo(point(stop)));
    showDialog('Confirm delivery pin', '<p>' + html(stop.clean) + '</p><p class="fineprint">Road entrance at ' +
      stop.lat.toFixed(5) + ', ' + stop.lon.toFixed(5) + ' · ' + metres + ' m from your pin</p>' +
      '<div class="inline-actions"><button type="button" class="primary" id="confirm-pin">Add delivery stop</button>' +
      '<button class="secondary" type="button" id="repick">Choose another pin</button></div>');
    $('confirm-pin').onclick = () => {
      $('dialog').close();
      openPhase(2);
      runPhase(2, {}, {add: true, manual: [lat, lng, raw]});
    };
  } catch (error) {
    if (!preview.isConnected || !$('dialog').open) return;
    showDialog('Check delivery pin', '<p>' + html(error.message) + '</p>' +
      '<button class="secondary" type="button" id="repick">Choose another pin</button>');
  }
  $('repick').onclick = () => {
    $('dialog').close();
    manualAddress = raw;
    $('map').classList.add('picking');
    mapNotice('Click the map to choose a delivery pin. Press Esc to cancel.');
  };
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && pickingWarehouses) {
    setWarehousePicking(false);
    $('pick-warehouses').focus({preventScroll: true});
  } else if (event.key === 'Escape' && manualAddress !== null) stopPicking();
});
$('map').addEventListener('keydown', event => {
  if (!busy && pickingWarehouses && event.key === 'Enter' && event.target === $('map')) {
    event.preventDefault();
    addWarehousePin(map.getCenter());
  }
});

function scenarioExport() {
  return {format: 'dispatch-lab-planner', version: 1, scenario};
}

function downloadFile(blob, filename) {
  const href = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = href;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}

function downloadScenario() {
  const blob = new Blob([JSON.stringify(scenarioExport(), null, 2)], {type: 'application/json'});
  downloadFile(blob, 'dispatch-lab-' + scenario.placement.seed + '-' + scenario.demand.seed + '.json');
}

async function downloadReport() {
  if (busy || !validRoutes()) return;
  const button = $('download-report');
  const status = $('report-feedback');
  const showStatus = (message, kind = '') => {
    status.className = 'phase-feedback ' + kind;
    status.textContent = message;
    feedback(5, message, kind);
  };
  busy = true;
  button.disabled = true;
  refreshWorkflow();
  showStatus('Preparing the PDF report…', 'working');
  try {
    const response = await fetch('/api/report', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(scenarioExport())
    });
    const type = response.headers.get('Content-Type') || '';
    if (!response.ok || !type.startsWith('application/pdf')) {
      const error = type.includes('application/json') ? (await response.json()).error : null;
      throw Error(error || 'The PDF report could not be generated. Try again.');
    }
    downloadFile(await response.blob(), 'dispatch-lab-report.pdf');
    showStatus('PDF report downloaded.');
  } catch (error) {
    showStatus(error.message, 'error');
  } finally {
    busy = false;
    button.disabled = false;
    refreshWorkflow();
  }
}

function validateReplay(payload) {
  let value = payload?.scenario;
  if (!value && Array.isArray(payload?.warehouses) && Array.isArray(payload?.orders)) {
    value = {
      ...emptyScenario(),
      placement: {warehouses: payload.warehouses, mode: payload.mode ?? 'planned', seed: payload.seed, activity: payload.activity},
      demand: {orders: payload.orders, seed: payload.seed, minutes: payload.minutes, traffic: payload.traffic}
    };
  } else if (payload?.format !== 'dispatch-lab-planner' || payload.version !== 1) {
    throw Error('Choose a scenario JSON exported by this planner.');
  }
  const validSite = item => item && typeof item.id === 'string' && item.id.length < 25 &&
    Number.isFinite(item.lat) && Number.isFinite(item.lon) && extent.contains(point(item));
  if (!Array.isArray(value?.placement?.warehouses) || value.placement.warehouses.length > 24 ||
      !value.placement.warehouses.every(validSite)) throw Error('The scenario contains invalid warehouses.');
  if (value.demand && (!Array.isArray(value.demand.orders) || value.demand.orders.length > 200 || !value.demand.orders.every(validSite))) {
    throw Error('The scenario contains invalid orders.');
  }
  if (value.assignment && (!value.demand || !Array.isArray(value.assignment.assignments) || !Array.isArray(value.assignment.active) ||
      value.assignment.assignments.some(row => !row || typeof row.orderId !== 'string' || typeof row.warehouseId !== 'string'))) {
    throw Error('The scenario contains an invalid warehouse assignment.');
  }
  if (value.routing && (!value.assignment || !Array.isArray(value.routing.routes) || value.routing.routes.length > 200 ||
      value.routing.routes.some(route => !Array.isArray(route?.orderIds) || !Array.isArray(route.etas) ||
        !Array.isArray(route.points) || route.points.some(pt => !Array.isArray(pt) || pt.length !== 2 || !pt.every(Number.isFinite))) ||
      value.routing.routes.length && (!value.routing.baseline || !value.routing.optimized || !value.routing.assumptions))) {
    throw Error('The scenario contains invalid driver routes.');
  }
  if (value.evaluated && (!value.demand || !value.routing?.routes.length)) throw Error('The scenario contains an incomplete evaluation.');
  return value;
}
function replay(value) {
  if (busy) throw Error('Wait for the current planner phase to finish.');
  clearFeedback();
  stopPicking();
  warehousePins.length = 0;
  selectedRoute = null;
  scenario = value;
  const apply = (id, val) => { if (val !== undefined && $(id)) $(id).value = val; };
  apply('mode', value.placement.mode === 'imported' ? 'planned' : value.placement.mode);
  $('mode').onchange();
  apply('warehouse-count', value.placement.warehouses.length);
  apply('warehouse-seed', value.placement.seed);
  apply('activity', value.placement.activity);
  apply('order-count', value.demand?.orders.length);
  apply('order-seed', value.demand?.seed);
  apply('minutes', value.demand?.minutes);
  apply('traffic', value.demand?.traffic);
  apply('solve-minutes', value.demand?.minutes);
  apply('solve-traffic', value.demand?.traffic);
  apply('solve-reach', value.demand?.reachKm ?? defaultReachKm);
  apply('fuel', value.routing?.assumptions?.fuelPrice);
  apply('mileage', value.routing?.assumptions?.mileage);
  apply('wages', value.routing?.assumptions?.driverRate);
  apply('site-cost', value.routing?.assumptions?.warehouseCost);
  opened = validRoutes() ? 5 : validAssignment() ? 4 : value.demand ? 3 : 2;
  render();
  $('dialog').close();
  announce('Saved scenario loaded.');
}

async function loadReplay(getPayload) {
  try {
    replay(validateReplay(await getPayload()));
  } catch (error) {
    if ($('replay-message')) $('replay-message').textContent = error.message;
  }
}

const historyKey = 'dispatch-lab-metro-v2';
function revisions() {
  try {
    const rows = JSON.parse(localStorage.getItem(historyKey));
    return Array.isArray(rows) ? rows.slice(0, 8) : [];
  } catch { return []; }
}

function saveRevision() {
  // Keep the editable inputs. Route geometry can exceed browser storage quotas.
  const {placement, demand} = scenario;
  const value = JSON.stringify({placement, demand});
  const recent = revisions().filter(row => row.value !== value);
  recent.unshift({value, time: new Date().toLocaleString()});
  try { localStorage.setItem(historyKey, JSON.stringify(recent.slice(0, 8))); }
  catch { /* The explicit download is still available in private browsing. */ }
}

function openNotes() {
  showDialog('Model, data and scenarios', '<h3>Warehouse placement and road reach</h3><p>Warehouse capacities and loads are simulated. The Instamart sample includes mapped pins, reported pins and approximate localities. ' +
    'Outbound road reach defaults to 5 km and can be changed when solving warehouse assignment. The metro road snapshot includes directed streets and modeled traffic.</p>' +
    '<h3>Warehouse and driver optimization</h3><p>Phase 3 uses OR-Tools CP-SAT to minimize active warehouses for the generated orders. Phase 4 keeps those assignments fixed, ' +
    'then minimizes the number of drivers within capacity and delivery deadlines. Each driver carries at most 8 load units and completes one trip back to the warehouse.</p>' +
    '<h3>Cost and interpretation</h3><p>Default rates are ₹100/L fuel at 40 km/L, ₹90 per driver-hour, and ₹100 per active warehouse per wave. Operating time includes dispatch, handover and return. ' +
    'Review the solver status and lower bound to distinguish a proved minimum from a best feasible result.</p>' +
    '<p><a href="MAP-DATA.txt">Road data and coverage</a> · <a href="evaluation.json">Benchmark results</a> · <a href="https://www.openstreetmap.org/copyright">OpenStreetMap licence</a></p>' +
    '<h3>Replay a saved scenario</h3><div class="inline-actions"><button class="secondary" type="button" data-sample="optimal">Load feasible example</button>' +
    '<button class="secondary" type="button" data-sample="infeasible">Load infeasible example</button></div>' +
    '<label for="replay-file">Upload exported scenario</label><input type="file" id="replay-file" accept=".json,application/json"><h3>Import warehouse candidates</h3>' +
    '<p>Upload a JSON array with name, lat, lon, role, date and HTTPS url. Up to ten unique sites within 300 m of a road are accepted.</p>' +
    '<input type="file" id="site-file" accept=".json,application/json" aria-label="Import warehouse candidates">' +
    '<h3>Recent inputs on this device</h3><div id="recent-inputs" class="inline-actions"></div><p id="replay-message" role="status"></p>');
  const recent = revisions();
  if (!recent.length) $('recent-inputs').textContent = 'No saved inputs yet.';
  for (const row of recent) {
    const button = document.createElement('button');
    button.className = 'secondary';
    button.textContent = row.time;
    button.onclick = () => loadReplay(() => ({format: 'dispatch-lab-planner', version: 1,
      scenario: {...emptyScenario(), ...JSON.parse(row.value)}}));
    $('recent-inputs').append(button);
  }
  $('site-file').onchange = async event => {
    const input = event.target;
    const file = input.files[0];
    if (!file || busy) return;
    input.disabled = true;
    try {
      const rows = JSON.parse(await file.text());
      const result = await post({op: 'import', rows}, 'action');
      if (!input.isConnected || !$('dialog').open || busy) return;
      replay({...emptyScenario(), placement: {mode: 'imported', seed: 375, warehouses: result.hubs}});
      feedback(1, result.hubs.length + ' imported · ' + result.rejected + ' rejected');
      saveRevision();
      $('fit-scenario').click();
    } catch (error) {
      if (input.isConnected) $('replay-message').textContent = error.message;
    } finally { input.disabled = false; }
  };
  $('replay-file').onchange = event => loadReplay(async () => {
    const file = event.target.files[0];
    if (!file) throw Error('Choose a scenario file.');
    if (file.size > 20 * 1024 * 1024) throw Error('Choose a JSON file smaller than 20 MB.');
    return JSON.parse(await file.text());
  });
  document.querySelectorAll('[data-sample]').forEach(button => button.onclick = () => loadReplay(async () => {
    const response = await fetch(button.dataset.sample + '.json');
    if (!response.ok) throw Error('The bundled example could not be loaded.');
    return response.json();
  }));
}
$('notes').onclick = $('footer-notes').onclick = openNotes;
render();
async function checkBackend() {
  let connected = false;
  try {
    const response = await fetch('/api/native');
    connected = response.ok && (await response.text()) === 'parcel-atlas-native';
  } catch {
    // The offline map and saved scenarios remain available on static hosts.
  }
  if (!connected) {
    $('backend-notice').textContent = 'For optimization, start the local server with python parcel-atlas/start.py.';
    $('backend-notice').hidden = false;
  }
}
checkBackend();
