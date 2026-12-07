export type SourceKind = 'synthetic' | 'proxy' | 'published' | 'manual';
export type RoadClass = 'minor' | 'tertiary' | 'secondary' | 'primary' | 'major';
export type LatLon = [number, number];

export interface Provenance {
  publisher?: string;
  source_url?: string;
  source_date?: string;
  accuracy_m?: number | null;
  verified_role?: boolean;
  original?: { lat: number; lon: number };
  placed_at?: { lat: number; lon: number };
}

export interface SnapResult {
  ok: boolean;
  reason?: string;
  message?: string;
  node_id?: number;
  lat?: number;
  lon?: number;
  snap_m?: number;
  locality?: string;
  road_classes?: string[];
  reach?: Record<string, number>;
}

export interface Order {
  id: string;
  node_id: number;
  lat: number;
  lon: number;
  locality: string;
  units: number;
  handover_s: number;
  generated_from: string | null;
  generated_from_removed?: boolean;
  distance_m: number;
  reach: Record<string, number>;
  address: string;
  source: 'synthetic' | 'manual';
  source_label: string;
  seed?: number;
  index?: number;
  snap_m?: number;
}

export interface DemandState { generator: string; profile: string; seed: number | null; next_index: number; next_id: number; requested: number; accepted: number }

export interface Hub {
  id: string;
  name: string;
  node_id: number;
  lat: number;
  lon: number;
  locality: string;
  road_classes: string[];
  snap_m: number;
  role: string;
  source: SourceKind;
  source_label: string;
  capacity_units: number;
  booked_units: number;
  free_units: number;
  activity_ratio: number;
  base_dispatch_s: number;
  beta_s: number;
  dispatch_delay_s: number;
  provenance: Provenance | null;
}

export interface Rejection { row: number; name: string; reason: string; message: string }

export interface ScenarioSource {
  kind: 'synthetic' | 'curated' | 'upload' | 'manual';
  seed?: number;
  count?: number;
  streams?: Record<string, string>;
  name?: string;
  sha256?: string | null;
  rows?: number;
  rejected: Rejection[];
}

export interface Versions { graph: string; graph_sha256: string; boundary: string; generator: string; profile: string }

export interface Scenario {
  scenario_id: string;
  revision: number;
  latest_revision: number;
  parent_revision: number | null;
  op: string;
  created_at: string;
  seed: number | null;
  versions: Versions;
  source: ScenarioSource;
  hubs: Hub[];
  orders: Order[];
  demand: DemandState;
  dropped_orders?: string[];
  boundary: { name: string; bbox: [number, number, number, number] };
}

export interface RevisionSummary { revision: number; parent_revision: number | null; op: string; created_at: string; seed: number | null; hub_count: number; order_count?: number; source: string }
export interface ScenarioSummary { id: string; title: string; created_at: string; updated_at: string; latest_revision: number; hub_count: number; order_count?: number }
export interface Coverage { cutoff_m: number; nodes_total: number; nodes_covered: number; share: number; per_hub: { id: string; nodes: number; new: number }[] }
export interface SourceFile { name: string; rows: number; sha256: string }

export interface Health {
  status: string;
  versions: Versions;
  counts: { nodes: number; directed_edges: number; one_way_edges: number; areas: number; places: number };
  attribution: string;
  license: string;
  license_url: string;
  osm_snapshot: string;
}

export interface Basemap {
  bbox: [number, number, number, number];
  roads: Record<RoadClass, LatLon[][]>;
  areas: [string, LatLon[]][];
  places: [string, number, number][];
  boundary: { properties: { name: string; version: string }; geometry: { coordinates: [number, number][][] } };
}

export interface ContextLayer { bbox: number[]; areas: [string, LatLon[]][]; lines: [string, LatLon[]][] }

export interface Catchment { hub_id: string; cutoff_m: number; band_m: number; nodes_reached: number; segments: number[]; bands: number[][] }

export type HubRequest =
  | { mode: 'random'; seed: number; count: number }
  | { mode: 'curated'; source_name: string }
  | { mode: 'upload'; rows: unknown[] }
  | { mode: 'empty' };

export type OrderRequest =
  | { operation: 'generate'; seed: number; count: number }
  | { operation: 'append'; seed?: number }
  | { operation: 'manual'; lat: number; lon: number; units: number; handover_s: number };

export interface NewHub { lat: number; lon: number; name: string; capacity_units: number; booked_units: number }

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public detail: Record<string, unknown> = {}) {
    super(message);
  }
}

async function request<T>(method: string, path: string, body?: unknown, headers: Record<string, string> = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, {
      method,
      headers: body === undefined ? headers : { 'Content-Type': 'application/json', ...headers },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, 'network', 'The planning service is not reachable. Start the backend and retry.');
  }
  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (!res.ok) {
    const d = data?.detail;
    if (Array.isArray(d)) throw new ApiError(res.status, 'validation', d.map((x: { msg: string }) => x.msg).join('; '));
    throw new ApiError(res.status, d?.code ?? 'error', d?.message ?? res.statusText, d ?? {});
  }
  return data as T;
}

const key = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random());

export const api = {
  health: () => request<Health>('GET', '/api/health'),
  basemap: () => request<Basemap>('GET', '/api/map/basemap'),
  context: () => request<ContextLayer>('GET', '/api/map/context'),
  sources: () => request<{ directory_present: boolean; sources: SourceFile[] }>('GET', '/api/sources'),
  scenarios: () => request<{ scenarios: ScenarioSummary[] }>('GET', '/api/scenarios?limit=50'),
  renameScenario: (id: string, title: string) => request<{ id: string; title: string }>('PATCH', `/api/scenarios/${encodeURIComponent(id)}`, { title }),
  deleteScenario: (id: string) => request<null>('DELETE', `/api/scenarios/${encodeURIComponent(id)}`),
  coverage: (id: string, revision: number) => request<Coverage>('GET', `/api/scenarios/${encodeURIComponent(id)}/coverage?revision=${revision}`),
  scenario: (id: string, revision?: number) =>
    request<Scenario>('GET', `/api/scenarios/${encodeURIComponent(id)}${revision ? `?revision=${revision}` : ''}`),
  revisions: (id: string) => request<{ revisions: RevisionSummary[] }>('GET', `/api/scenarios/${encodeURIComponent(id)}/revisions`),
  create: (hubs: HubRequest, title?: string) => request<Scenario>('POST', '/api/scenarios', { hubs, title }),
  replaceHubs: (id: string, expected: number, hubs: HubRequest) =>
    request<Scenario>('POST', `/api/scenarios/${encodeURIComponent(id)}/hubs`, { expected_revision: expected, ...hubs }, { 'Idempotency-Key': key() }),
  editHub: (id: string, hub: string, expected: number, capacity: number, booked: number, name?: string) =>
    request<Scenario>('PATCH', `/api/scenarios/${encodeURIComponent(id)}/hubs/${hub}`,
      { expected_revision: expected, capacity_units: capacity, booked_units: booked, name }, { 'Idempotency-Key': key() }),
  snap: (lat: number, lon: number, scenarioId?: string, revision?: number, kind: 'hub' | 'order' = 'hub') =>
    request<SnapResult>('POST', '/api/snap', { lat, lon, scenario_id: scenarioId, revision, kind }),
  orders: (id: string, expected: number, req: OrderRequest) =>
    request<Scenario>('POST', `/api/scenarios/${encodeURIComponent(id)}/orders`, { expected_revision: expected, ...req }, { 'Idempotency-Key': key() }),
  removeOrder: (id: string, order: string, expected: number) =>
    request<Scenario>('DELETE', `/api/scenarios/${encodeURIComponent(id)}/orders/${order}?expected_revision=${expected}`, undefined, { 'Idempotency-Key': key() }),
  clearOrders: (id: string, expected: number) =>
    request<Scenario>('DELETE', `/api/scenarios/${encodeURIComponent(id)}/orders?expected_revision=${expected}`, undefined, { 'Idempotency-Key': key() }),
  addHub: (id: string, expected: number, hub: NewHub) =>
    request<Scenario>('POST', `/api/scenarios/${encodeURIComponent(id)}/hubs/manual`, { expected_revision: expected, ...hub }, { 'Idempotency-Key': key() }),
  removeHub: (id: string, hub: string, expected: number) =>
    request<Scenario>('DELETE', `/api/scenarios/${encodeURIComponent(id)}/hubs/${hub}?expected_revision=${expected}`, undefined, { 'Idempotency-Key': key() }),
  restore: (id: string, expected: number, revision: number) =>
    request<Scenario>('POST', `/api/scenarios/${encodeURIComponent(id)}/restore`, { expected_revision: expected, revision }, { 'Idempotency-Key': key() }),
  catchment: (id: string, hub: string, revision: number) =>
    request<Catchment>('GET', `/api/scenarios/${encodeURIComponent(id)}/hubs/${hub}/catchment?revision=${revision}`),
};
