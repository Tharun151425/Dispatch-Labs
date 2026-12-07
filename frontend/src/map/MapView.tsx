import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import type { Basemap, Catchment, ContextLayer, Hub, Order, SnapResult } from '../api';
import { VectorBasemap } from './basemap';

export const BAND_COLORS = ['#1e3a8a', '#1d4ed8', '#3b82f6', '#60a5fa', '#93c5fd'];
const OUTER: L.LatLngTuple[] = [[-85, -180], [-85, 180], [85, 180], [85, -180]];
const EXTENT = L.latLngBounds([12.84, 77.40], [13.10, 77.80]);
const STUDY = L.latLngBounds([12.925, 77.555], [13.014, 77.652]);

export type TileMode = 'offline' | 'osm';
export type Tool = 'select' | 'add' | 'order';
export interface Pending { kind: 'hub' | 'order'; click: [number, number]; snap: SnapResult | null }
export interface Insets { top: number; right: number; bottom: number; left: number }
export interface MapHandle { zoomIn: () => void; zoomOut: () => void; fit: () => void }

interface Props {
  basemap: Basemap | null;
  context: ContextLayer | null;
  hubs: Hub[];
  hubSetKey: string;
  orders: Order[];
  selected: string | null;
  selectedOrder: string | null;
  catchment: Catchment | null;
  tileMode: TileMode;
  tool: Tool;
  pending: Pending | null;
  insets: Insets;
  onSelect: (id: string | null) => void;
  onSelectOrder: (id: string | null) => void;
  onPlace: (lat: number, lon: number) => void;
  onTileStatus: (ok: boolean) => void;
  onZoom?: (z: number) => void;
}

const shortId = (id: string) => id.replace(/^H0?/, '');
const lineWidth = (z: number) => (z >= 16.5 ? 5 : z >= 15.5 ? 4 : z >= 14.5 ? 3.2 : 2.4);
const esc = (s: string) => s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

function pinHtml(h: Hub, i: number, animate: boolean) {
  return `<div class="pin pin--${h.source}${animate ? ' is-dropping' : ''}" style="--i:${i}">` +
    `<span class="pin__pulse"></span><span class="pin__shape"></span><span class="pin__id">${shortId(h.id)}</span></div>`;
}

function orderTip(o: Order) {
  const hubs = Object.keys(o.reach);
  return `<div class="tip"><div class="tip__title">${o.id} · ${esc(o.locality)}</div>` +
    `<div class="tip__meta">${esc(o.address)}</div>` +
    `<div class="tip__grid"><span>Parcels</span><b>${o.units} unit${o.units > 1 ? 's' : ''}</b>` +
    `<span>Handover</span><b>${Math.round(o.handover_s / 60 * 10) / 10} min</b>` +
    `<span>Reachable from</span><b>${hubs.join(', ')}</b></div></div>`;
}

function tipHtml(h: Hub) {
  return `<div class="tip"><div class="tip__title">${esc(h.name)}</div>` +
    `<div class="tip__meta">${h.id} · ${esc(h.locality)}</div>` +
    `<div class="tip__grid"><span>Free capacity</span><b>${h.free_units} / ${h.capacity_units}</b>` +
    `<span>Dispatch delay</span><b>${h.dispatch_delay_s} s</b></div></div>`;
}

const MapView = forwardRef<MapHandle, Props>(function MapView(p, ref) {
  const host = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const base = useRef<VectorBasemap | null>(null);
  const markers = useRef(new Map<string, L.Marker>());
  const groups = useRef<Record<'hubs' | 'catch' | 'labels' | 'pending' | 'orders' | 'links', L.LayerGroup> | null>(null);
  const orderMarkers = useRef(new Map<string, L.Marker>());
  const seenOrders = useRef<{ scenario: string; ids: Set<string> }>({ scenario: '', ids: new Set() });
  const catchLines = useRef<[L.Polyline, L.Polyline][]>([]);
  const lastKey = useRef('');
  const cb = useRef(p);
  cb.current = p;
  const [zoom, setZoom] = useState(13);

  const padding = () => {
    const i = cb.current.insets;
    return { paddingTopLeft: L.point(i.left + 40, i.top + 40), paddingBottomRight: L.point(i.right + 40, i.bottom + 40) };
  };

  const fit = () => {
    const map = mapRef.current;
    if (!map) return;
    const hubs = cb.current.hubs;
    const bounds = hubs.length > 1 ? L.latLngBounds(hubs.map((h) => [h.lat, h.lon] as L.LatLngTuple)) : STUDY;
    if (hubs.length === 1) map.setView([hubs[0].lat, hubs[0].lon], 15);
    else map.fitBounds(bounds, { ...padding(), maxZoom: 15 });
  };

  useImperativeHandle(ref, () => ({
    zoomIn: () => mapRef.current?.zoomIn(),
    zoomOut: () => mapRef.current?.zoomOut(),
    fit,
  }));

  useEffect(() => {
    const map = L.map(host.current!, {
      zoomControl: false, zoomSnap: 0.25, zoomDelta: 0.5, minZoom: 12, maxZoom: 18,
      maxBounds: EXTENT, maxBoundsViscosity: 0.7,
    });
    map.fitBounds(STUDY, padding());
    map.attributionControl.setPrefix(false);
    map.createPane('mask').style.zIndex = '320';
    map.createPane('catchment').style.zIndex = '350';
    map.createPane('labels').style.zIndex = '380';
    map.createPane('pending').style.zIndex = '640';
    map.createPane('orders').style.zIndex = '590';
    map.createPane('links').style.zIndex = '395';
    map.getPane('labels')!.style.pointerEvents = 'none';
    L.control.scale({ imperial: false, position: 'bottomleft', maxWidth: 110 }).addTo(map);
    base.current = new VectorBasemap().addTo(map);
    groups.current = {
      hubs: L.layerGroup().addTo(map), catch: L.layerGroup().addTo(map),
      labels: L.layerGroup().addTo(map), pending: L.layerGroup().addTo(map),
      orders: L.layerGroup().addTo(map), links: L.layerGroup().addTo(map),
    };
    map.on('click', (e: L.LeafletMouseEvent) => {
      if (cb.current.tool !== 'select') cb.current.onPlace(e.latlng.lat, e.latlng.lng);
      else { cb.current.onSelect(null); cb.current.onSelectOrder(null); }
    });
    map.on('zoomend', () => { setZoom(map.getZoom()); cb.current.onZoom?.(map.getZoom()); });
    mapRef.current = map;
    setZoom(map.getZoom());
    return () => { map.remove(); mapRef.current = null; markers.current.clear(); orderMarkers.current.clear(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !p.basemap) return;
    base.current?.setCore(p.basemap);
    const ring = p.basemap.boundary.geometry.coordinates[0].map(([lon, lat]) => [lat, lon] as L.LatLngTuple);
    const layers = [
      L.polygon([OUTER, ring], { pane: 'mask', stroke: false, fillColor: '#e2e7ee', fillOpacity: 0.72, interactive: false }),
      L.polyline(ring, { pane: 'mask', color: '#334155', weight: 6, opacity: 0.05, interactive: false }),
      L.polyline(ring, { pane: 'mask', color: '#475569', weight: 1.5, opacity: 0.65, dashArray: '2 6', lineCap: 'round', interactive: false }),
    ];
    layers.forEach((l) => l.addTo(map));
    map.attributionControl.addAttribution('<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap</a>');
    return () => layers.forEach((l) => l.remove());
  }, [p.basemap]);

  useEffect(() => { if (p.context) base.current?.setContext(p.context); }, [p.context]);

  useEffect(() => {
    const layer = groups.current?.labels;
    if (!layer || !p.basemap) return;
    layer.clearLayers();
    const major = new Set(['Malleshwaram', 'Shivajinagar', 'Indiranagar', 'Koramangala', 'Jayanagar', 'Chickpet', 'Halasuru', 'Basavanagudi', 'Frazer Town', 'Domlur']);
    p.basemap.places.forEach(([name, lat, lon]) => {
      if (zoom < 13 && !major.has(name)) return;
      L.marker([lat, lon], {
        pane: 'labels', interactive: false, keyboard: false,
        icon: L.divIcon({ className: '', html: `<div class="place${major.has(name) ? ' place--major' : ''}">${name}</div>`, iconSize: [0, 0] }),
      }).addTo(layer);
    });
  }, [p.basemap, zoom]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (p.tileMode !== 'osm') { cb.current.onTileStatus(true); return; }
    let errors = 0, loads = 0;
    const layer = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, opacity: 0.9, crossOrigin: true, className: 'osm-tiles' });
    layer.on('tileerror', () => { if (++errors >= 2 && loads === 0) cb.current.onTileStatus(false); });
    layer.on('tileload', () => { loads++; cb.current.onTileStatus(true); });
    layer.addTo(map);
    return () => { layer.remove(); };
  }, [p.tileMode]);

  useEffect(() => {
    const group = groups.current?.hubs;
    if (!group) return;
    const animate = p.hubSetKey !== lastKey.current && !matchMedia('(prefers-reduced-motion: reduce)').matches;
    const previous = new Set(lastKey.current.split(':')[1]?.split(',') ?? []);
    lastKey.current = p.hubSetKey;
    group.clearLayers();
    markers.current.clear();
    p.hubs.forEach((h, i) => {
      const m = L.marker([h.lat, h.lon], {
        icon: L.divIcon({ className: 'pin-icon', html: pinHtml(h, i, animate && !previous.has(String(h.node_id))), iconSize: [44, 44], iconAnchor: [22, 22] }),
        title: `${h.id} · ${h.name}`, alt: `${h.id} · ${h.name}`, riseOnHover: true, keyboard: true,
      });
      m.bindTooltip(tipHtml(h), { direction: 'top', offset: [0, -20], className: 'hub-tooltip', opacity: 1 });
      m.on('click', (e) => { L.DomEvent.stopPropagation(e); cb.current.onSelect(h.id); });
      m.on('add', () => {
        const el = m.getElement();
        if (!el) return;
        el.setAttribute('role', 'button');
        el.setAttribute('aria-label', `${h.id}, ${h.name}. ${h.source_label}. ${h.free_units} of ${h.capacity_units} units free.`);
        el.addEventListener('focus', () => m.openTooltip());
        el.addEventListener('blur', () => m.closeTooltip());
        el.addEventListener('keydown', (ev) => {
          if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); cb.current.onSelect(h.id); }
        });
      });
      m.addTo(group);
      markers.current.set(h.id, m);
    });
  }, [p.hubs, p.hubSetKey]);

  useEffect(() => {
    markers.current.forEach((m, id) => {
      const on = id === p.selected;
      m.getElement()?.querySelector('.pin')?.classList.toggle('is-selected', on);
      m.setZIndexOffset(on ? 1000 : 0);
    });
    const h = p.hubs.find((x) => x.id === p.selected);
    const map = mapRef.current;
    if (!h || !map) return;
    const pt = map.latLngToContainerPoint([h.lat, h.lon]);
    const size = map.getSize();
    const i = p.insets;
    if (pt.x < i.left + 40 || pt.x > size.x - i.right - 40 || pt.y < i.top + 40 || pt.y > size.y - i.bottom - 40) {
      // Bring the hub to the middle of the area left visible between the floating panels.
      map.panBy([pt.x - (i.left + size.x - i.right) / 2, pt.y - (i.top + size.y - i.bottom) / 2]);
    }
  }, [p.selected, p.hubs, p.insets]);

  // Orders: small circles. New ones appear in batches of six unless reduced motion is on.
  useEffect(() => {
    const group = groups.current?.orders;
    if (!group) return;
    const scenarioKey = p.hubSetKey.split(':')[0];
    const seen = seenOrders.current;
    const fresh = seen.scenario === scenarioKey;
    const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
    group.clearLayers();
    orderMarkers.current.clear();
    let batch = 0;
    p.orders.forEach((o) => {
      const isNew = fresh && !seen.ids.has(o.id) && !reduce;
      const delay = isNew ? Math.floor(batch++ / 6) : 0;
      const m = L.marker([o.lat, o.lon], {
        pane: 'orders', keyboard: true, title: `${o.id} · ${o.locality}`, alt: `${o.id} · ${o.locality}`,
        icon: L.divIcon({
          className: 'order-icon', iconSize: [22, 22], iconAnchor: [11, 11],
          html: `<div class="order order--${o.source}${isNew ? ' is-new' : ''}" style="--b:${delay}"><i></i></div>`,
        }),
      });
      m.bindTooltip(orderTip(o), { direction: 'top', offset: [0, -8], className: 'hub-tooltip', opacity: 1 });
      m.on('click', (e) => { L.DomEvent.stopPropagation(e); cb.current.onSelectOrder(o.id); });
      m.on('add', () => {
        const el = m.getElement();
        if (!el) return;
        el.setAttribute('role', 'button');
        el.setAttribute('aria-label', `Order ${o.id}, ${o.units} units, ${o.locality}`);
        el.addEventListener('focus', () => m.openTooltip());
        el.addEventListener('blur', () => m.closeTooltip());
        el.addEventListener('keydown', (ev) => {
          if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); cb.current.onSelectOrder(o.id); }
        });
      });
      m.addTo(group);
      orderMarkers.current.set(o.id, m);
    });
    seenOrders.current = { scenario: scenarioKey, ids: new Set(p.orders.map((o) => o.id)) };
  }, [p.orders, p.hubSetKey]);

  // Selection styling: selected order, and orders a selected hub cannot reach are dimmed.
  useEffect(() => {
    const hub = p.selected;
    orderMarkers.current.forEach((m, id) => {
      const o = p.orders.find((x) => x.id === id);
      const el = m.getElement()?.querySelector('.order');
      if (!el || !o) return;
      el.classList.toggle('is-selected', id === p.selectedOrder);
      el.classList.toggle('is-dim', !!hub && !(hub in o.reach));
      m.setZIndexOffset(id === p.selectedOrder ? 1000 : 0);
    });
    const links = groups.current?.links;
    if (!links) return;
    links.clearLayers();
    const o = p.orders.find((x) => x.id === p.selectedOrder);
    if (!o) return;
    Object.keys(o.reach).forEach((hid) => {
      const h = p.hubs.find((x) => x.id === hid);
      if (!h) return;
      const own = hid === o.generated_from;
      L.polyline([[o.lat, o.lon], [h.lat, h.lon]], {
        pane: 'links', color: own ? '#ea580c' : '#64748b', weight: own ? 2.2 : 1.5,
        opacity: own ? 0.9 : 0.6, dashArray: own ? undefined : '4 6', interactive: false,
      }).addTo(links);
    });
  }, [p.selected, p.selectedOrder, p.orders, p.hubs]);

  useEffect(() => {
    const group = groups.current?.catch;
    if (!group) return;
    group.clearLayers();
    catchLines.current = [];
    if (!p.catchment) return;
    const renderer = L.canvas({ pane: 'catchment', padding: 0.4 });
    const w = lineWidth(mapRef.current?.getZoom() ?? 13);
    for (let b = p.catchment.bands.length - 1; b >= 0; b--) {
      const flat = p.catchment.bands[b];
      const segs: L.LatLngTuple[][] = [];
      for (let i = 0; i < flat.length; i += 4) segs.push([[flat[i], flat[i + 1]], [flat[i + 2], flat[i + 3]]]);
      const under = L.polyline(segs, { renderer, color: '#ffffff', weight: w + 2.5, opacity: 0.7, interactive: false }).addTo(group);
      const over = L.polyline(segs, { renderer, color: BAND_COLORS[b], weight: w, opacity: 0.92, interactive: false }).addTo(group);
      catchLines.current.push([under, over]);
    }
  }, [p.catchment]);

  useEffect(() => {
    const w = lineWidth(zoom);
    catchLines.current.forEach(([u, o]) => { u.setStyle({ weight: w + 2.5 }); o.setStyle({ weight: w }); });
  }, [zoom]);

  useEffect(() => {
    const group = groups.current?.pending;
    if (!group) return;
    group.clearLayers();
    if (!p.pending) return;
    const [lat, lon] = p.pending.click;
    const s = p.pending.snap;
    if (!s) {
      L.marker([lat, lon], { pane: 'pending', interactive: false, keyboard: false,
        icon: L.divIcon({ className: '', html: '<div class="ghost ghost--loading"></div>', iconSize: [0, 0] }) }).addTo(group);
      return;
    }
    const color = !s.ok ? '#ef4444' : p.pending.kind === 'order' ? '#ea580c' : '#2563eb';
    if (s.lat != null && s.lon != null) {
      L.polyline([[lat, lon], [s.lat, s.lon]], { pane: 'pending', color, weight: 1.8, dashArray: '3 5', interactive: false }).addTo(group);
      L.circleMarker([lat, lon], { pane: 'pending', radius: 3.5, color: '#fff', weight: 1.5, fillColor: color, fillOpacity: 1, interactive: false }).addTo(group);
    }
    const at: L.LatLngTuple = s.lat != null && s.lon != null ? [s.lat, s.lon] : [lat, lon];
    L.marker(at, { pane: 'pending', interactive: false, keyboard: false,
      icon: L.divIcon({ className: '', html: `<div class="ghost ${s.ok ? 'ghost--ok' : 'ghost--bad'}${p.pending.kind === 'order' ? ' ghost--order' : ''}"><i></i></div>`, iconSize: [0, 0] }) }).addTo(group);
  }, [p.pending]);

  useEffect(() => { host.current?.classList.toggle('is-adding', p.tool !== 'select'); }, [p.tool]);

  return <div ref={host} className="map" role="application" aria-label="Bengaluru road map" />;
});

export default MapView;
