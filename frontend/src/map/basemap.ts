import L from 'leaflet';
import type { Basemap, ContextLayer, LatLon, RoadClass } from '../api';

/**
 * Offline vector basemap. Road, park and water geometry from the pinned OSM graph is
 * projected once to Web Mercator (zoom-0 pixel units), bucketed in a spatial grid and
 * painted into 256 px canvas tiles on demand, so pan and zoom stay smooth without any
 * tile server.
 */

const CLASSES: RoadClass[] = ['minor', 'tertiary', 'secondary', 'primary', 'major'];
const BUCKET = 256 / 2 ** 14; // one zoom-14 tile in zoom-0 units

type Feature = { pts: Float64Array; x0: number; y0: number; x1: number; y1: number; ctx: boolean };
type Road = Feature & { cls: number };
type Area = Feature & { water: boolean };

// Road widths (px) at zoom stops 12..18, interpolated exponentially between stops.
const WIDTH: Record<RoadClass, number[]> = {
  minor: [0.45, 0.8, 1.6, 3.2, 6, 11, 20],
  tertiary: [0.8, 1.4, 2.4, 4.2, 7.5, 13, 23],
  secondary: [1.1, 1.8, 3, 5, 8.5, 15, 26],
  primary: [1.5, 2.3, 3.6, 6, 10, 17, 29],
  major: [2, 2.9, 4.4, 7, 11.5, 19, 32],
};
// Cool, light cartography: white streets on soft grey land, warm arterials, mint parks, clear blue water.
const FILL: Record<RoadClass, string> = {
  minor: '#ffffff', tertiary: '#ffffff', secondary: '#ffffff', primary: '#fff6df', major: '#ffeabb',
};
const CASE: Record<RoadClass, string> = {
  minor: '#dbe0e7', tertiary: '#d0d6df', secondary: '#c5cdd8', primary: '#ecd298', major: '#e4bd6c',
};
export const LAND = '#eef1f5';
const PARK = '#d3ead8';
const PARK_EDGE = '#bfe0c7';
const WATER = '#b7d8f2';
const WATER_EDGE = '#99c7ea';
const MINOR_FAR = '#e1e6ec';

function width(cls: RoadClass, z: number): number {
  const stops = WIDTH[cls];
  const t = Math.max(0, Math.min(stops.length - 1, z - 12));
  const i = Math.min(stops.length - 2, Math.floor(t));
  const f = t - i;
  return stops[i] * Math.pow(stops[i + 1] / stops[i], f);
}

function project(lat: number, lon: number): [number, number] {
  const s = Math.sin((lat * Math.PI) / 180);
  return [((lon + 180) / 360) * 256, (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * 256];
}

function feature(points: LatLon[], ctx: boolean): Feature {
  const pts = new Float64Array(points.length * 2);
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  points.forEach(([lat, lon], i) => {
    const [x, y] = project(lat, lon);
    pts[2 * i] = x;
    pts[2 * i + 1] = y;
    if (x < x0) x0 = x;
    if (y < y0) y0 = y;
    if (x > x1) x1 = x;
    if (y > y1) y1 = y;
  });
  return { pts, x0, y0, x1, y1, ctx };
}

class Index<T extends Feature> {
  items: T[] = [];
  private buckets = new Map<number, number[]>();
  private stamp: Int32Array = new Int32Array(0);
  private query = 0;

  add(f: T) {
    const id = this.items.push(f) - 1;
    for (let bx = Math.floor(f.x0 / BUCKET); bx <= Math.floor(f.x1 / BUCKET); bx++)
      for (let by = Math.floor(f.y0 / BUCKET); by <= Math.floor(f.y1 / BUCKET); by++) {
        const k = bx * 1_000_003 + by;
        const list = this.buckets.get(k);
        if (list) list.push(id);
        else this.buckets.set(k, [id]);
      }
  }

  seal() { this.stamp = new Int32Array(this.items.length); }

  search(x0: number, y0: number, x1: number, y1: number): T[] {
    this.query++;
    const out: T[] = [];
    for (let bx = Math.floor(x0 / BUCKET); bx <= Math.floor(x1 / BUCKET); bx++)
      for (let by = Math.floor(y0 / BUCKET); by <= Math.floor(y1 / BUCKET); by++) {
        const list = this.buckets.get(bx * 1_000_003 + by);
        if (!list) continue;
        for (const id of list) {
          if (this.stamp[id] === this.query) continue;
          this.stamp[id] = this.query;
          const f = this.items[id];
          if (f.x1 >= x0 && f.x0 <= x1 && f.y1 >= y0 && f.y0 <= y1) out.push(f);
        }
      }
    return out;
  }
}

export class VectorBasemap extends L.GridLayer {
  private roads = new Index<Road>();
  private areas = new Index<Area>();
  private ready = false;

  constructor(options?: L.GridLayerOptions) {
    super({ tileSize: 256, updateWhenZooming: false, keepBuffer: 3, ...options });
  }

  setCore(data: Basemap) {
    CLASSES.forEach((cls, c) => data.roads[cls]?.forEach((line) => this.roads.add({ ...feature(line, false), cls: c })));
    data.areas.forEach(([kind, poly]) => this.areas.add({ ...feature(poly, false), water: /water|lake|reservoir/.test(kind) }));
    this.finish();
  }

  setContext(data: ContextLayer) {
    const cls = (road: string): number => {
      if (/motorway|trunk/.test(road)) return 4;
      if (/primary/.test(road)) return 3;
      if (/secondary/.test(road)) return 2;
      if (/tertiary/.test(road)) return 1;
      return 0;
    };
    data.lines.forEach(([road, line]) => this.roads.add({ ...feature(line, true), cls: cls(road) }));
    data.areas.forEach(([kind, poly]) => this.areas.add({ ...feature(poly, true), water: kind === 'water' }));
    this.finish();
  }

  private finish() {
    this.roads.seal();
    this.areas.seal();
    this.ready = true;
    this.redraw();
  }

  protected createTile(coords: L.Coords): HTMLElement {
    const tile = document.createElement('canvas');
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    tile.width = tile.height = 256 * ratio;
    const g = tile.getContext('2d');
    if (!g) return tile;
    g.scale(ratio, ratio);
    g.fillStyle = LAND;
    g.fillRect(0, 0, 256, 256);
    if (!this.ready) return tile;

    const z = coords.z;
    const k = 2 ** z;
    const ox = coords.x * 256, oy = coords.y * 256;
    const margin = (width('major', z) + 4) / k;
    const x0 = ox / k - margin, y0 = oy / k - margin, x1 = (ox + 256) / k + margin, y1 = (oy + 256) / k + margin;

    const trace = (f: Feature, path: Path2D, close: boolean) => {
      const p = f.pts;
      path.moveTo(p[0] * k - ox, p[1] * k - oy);
      for (let i = 2; i < p.length; i += 2) path.lineTo(p[i] * k - ox, p[i + 1] * k - oy);
      if (close) path.closePath();
    };

    // Parks and water.
    const park = new Path2D(), water = new Path2D();
    for (const a of this.areas.search(x0, y0, x1, y1)) {
      if ((a.x1 - a.x0) * k < 1.2 && (a.y1 - a.y0) * k < 1.2) continue;
      trace(a, a.water ? water : park, true);
    }
    g.fillStyle = PARK;
    g.fill(park);
    g.fillStyle = WATER;
    g.fill(water);
    if (z >= 15) {
      g.lineWidth = 0.8;
      g.strokeStyle = PARK_EDGE;
      g.stroke(park);
      g.strokeStyle = WATER_EDGE;
      g.stroke(water);
    }

    // Roads: one path per class, casings first then fills so junctions merge cleanly.
    const paths = CLASSES.map(() => new Path2D());
    for (const r of this.roads.search(x0, y0, x1, y1)) trace(r, paths[r.cls], false);
    g.lineCap = 'round';
    g.lineJoin = 'round';
    CLASSES.forEach((cls, c) => {
      if (cls === 'minor' && z < 14) return;
      g.lineWidth = width(cls, z) + (z >= 15 ? 2 : 1.4);
      g.strokeStyle = CASE[cls];
      g.stroke(paths[c]);
    });
    CLASSES.forEach((cls, c) => {
      g.lineWidth = width(cls, z);
      g.strokeStyle = cls === 'minor' && z < 14 ? MINOR_FAR : FILL[cls];
      g.stroke(paths[c]);
    });
    return tile;
  }
}
