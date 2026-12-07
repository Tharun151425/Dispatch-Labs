import { useEffect, useState, type ReactNode } from 'react';
import type { Catchment, Coverage, Hub, NewHub, Order } from '../api';
import { BAND_COLORS, type Pending } from '../map/MapView';
import { Icon } from './icons';

interface Props {
  hubs: Hub[];
  selected: Hub | null;
  pending: Pending | null;
  coverage: Coverage | null;
  catchment: Catchment | null;
  catchmentLoading: boolean;
  showCatchment: boolean;
  readOnly: boolean;
  busy: boolean;
  onSelect: (id: string | null) => void;
  onToggleCatchment: (on: boolean) => void;
  onEdit: (hub: Hub, capacity: number, booked: number, name: string) => void;
  onRemove: (hub: Hub) => void;
  onConfirmPlace: (hub: NewHub) => void;
  onCancelPlace: () => void;
  onStartPlacing: () => void;
  orders: Order[];
  selectedOrder: Order | null;
  tab: 'hubs' | 'orders';
  onTab: (t: 'hubs' | 'orders') => void;
  onSelectOrder: (id: string | null) => void;
  onRemoveOrder: (o: Order) => void;
  onConfirmOrder: (units: number, handover_s: number) => void;
}

const km = (m: number) => `${(m / 1000).toFixed(1)} km`;

const pct = (x: number) => `${Math.round(x * 100)}%`;
const delay = (cap: number, booked: number) => Math.ceil(60 + (150 * booked) / cap);
const roads = (r: string[] = []) => r.map((x) => x.replace('_link', ' link')).join(', ') || '—';

export function Badge({ hub, size = 'md' }: { hub: Pick<Hub, 'id' | 'source'>; size?: 'md' | 'lg' }) {
  return <span className={`badge badge--${hub.source} badge--${size}`} aria-hidden="true"><i /><b>{hub.id.replace(/^H0?/, '')}</b></span>;
}

function Kv({ label, children }: { label: string; children: ReactNode }) {
  return <div className="kv"><dt>{label}</dt><dd>{children}</dd></div>;
}

function Workload({ cap, booked, onCap, onBooked, disabled }: {
  cap: string; booked: string; onCap: (v: string) => void; onBooked: (v: string) => void; disabled?: boolean;
}) {
  return (
    <div className="row2">
      <label className="field"><span>Capacity</span>
        <div className="input-wrap"><input inputMode="numeric" value={cap} disabled={disabled} onChange={(e) => onCap(e.target.value.replace(/\D/g, ''))} /><em>units</em></div>
      </label>
      <label className="field"><span>Already booked</span>
        <div className="input-wrap"><input inputMode="numeric" value={booked} disabled={disabled} onChange={(e) => onBooked(e.target.value.replace(/\D/g, ''))} /><em>units</em></div>
      </label>
    </div>
  );
}

function valid(c: number, b: number) {
  return Number.isInteger(c) && Number.isInteger(b) && c >= 1 && c <= 500 && b >= 0 && b <= c;
}

/* ---------- Hub list ---------- */

function HubList({ hubs, coverage, onSelect, onStartPlacing, readOnly }: {
  hubs: Hub[]; coverage: Coverage | null; onSelect: (id: string) => void; onStartPlacing: () => void; readOnly: boolean;
}) {
  if (!hubs.length) {
    return (
      <div className="empty">
        <div className="empty__art"><span /><span /><span /><Icon name="target" size={24} /></div>
        <h3>Start by placing hubs</h3>
        <p>Click streets on the map to add candidate hubs, or generate a set from the panel on the left.</p>
        {!readOnly && <button className="btn btn--primary" onClick={onStartPlacing}><Icon name="target" size={16} /> Place a hub</button>}
        <ol className="empty__steps">
          <li><b>1</b><span>Turn on <em>Place hub</em> or press <kbd>A</kbd></span></li>
          <li><b>2</b><span>Click a street inside the dashed boundary</span></li>
          <li><b>3</b><span>Name it, set capacity, and add</span></li>
        </ol>
      </div>
    );
  }
  const reach = new Map(coverage?.per_hub.map((r) => [r.id, r]) ?? []);
  const maxReach = Math.max(1, ...(coverage?.per_hub.map((r) => r.nodes) ?? [1]));
  return (
    <>
      <ul className="hubs">
        {hubs.map((h) => {
          const r = reach.get(h.id);
          return (
            <li key={h.id}>
              <button onClick={() => onSelect(h.id)}>
                <Badge hub={h} />
                <span className="hubs__main">
                  <b>{h.name}</b>
                  <em>{h.locality} · {h.source_label}</em>
                  <span className="hubs__stats">
                    <span title="Free handling capacity"><Icon name="box" size={12} /> {h.free_units}/{h.capacity_units}</span>
                    <span title="Dispatch delay"><Icon name="clock" size={12} /> {h.dispatch_delay_s}s</span>
                    {r && <span title="Intersections within 5 km by road"><Icon name="route" size={12} /> {(r.nodes / 1000).toFixed(1)}k</span>}
                  </span>
                </span>
                <span className="hubs__side">
                  <span className="ring" style={{ ['--p' as string]: `${Math.round((1 - h.activity_ratio) * 100)}` }} title={`${pct(1 - h.activity_ratio)} free`} />
                  <em>{pct(1 - h.activity_ratio)}</em>
                </span>
                {r && <span className="hubs__reach" aria-hidden="true"><i style={{ width: `${(r.nodes / maxReach) * 100}%` }} /></span>}
              </button>
            </li>
          );
        })}
      </ul>
    </>
  );
}

/* ---------- Placement form ---------- */

function PlaceForm({ pending, busy, onConfirm, onCancel }: { pending: Pending; busy: boolean; onConfirm: (h: NewHub) => void; onCancel: () => void }) {
  const s = pending.snap;
  const [name, setName] = useState('');
  const [cap, setCap] = useState('40');
  const [booked, setBooked] = useState('8');
  const c = Number(cap), b = Number(booked);
  const ok = !!s?.ok && valid(c, b);

  return (
    <div className="detail">
      <div className="panel-head panel-head--row">
        <div>
          <span className="overline">New hub</span>
          <h2>{!s ? 'Checking location…' : s.locality ?? 'Outside the study area'}</h2>
        </div>
        <button className="icon-btn" onClick={onCancel} aria-label="Cancel placement"><Icon name="close" size={16} /></button>
      </div>

      {s && !s.ok && (
        <div className="callout callout--error" role="alert">
          <div className="callout__head"><Icon name="alert" size={15} /> Can't place a hub here</div>
          <p>{s.message}. Click another street on the map.</p>
        </div>
      )}

      {s?.ok && (
        <>
          <div className="card">
            <dl>
              <Kv label="Snapped to">road node #{s.node_id}</Kv>
              <Kv label="Moved">{Math.round(s.snap_m ?? 0)} m to the nearest street</Kv>
              <Kv label="Street type">{roads(s.road_classes)}</Kv>
              <Kv label="Coordinates"><span className="mono">{s.lat?.toFixed(5)}, {s.lon?.toFixed(5)}</span></Kv>
            </dl>
          </div>
          <div className="card form">
            <label className="field"><span>Name</span>
              <input value={name} maxLength={80} placeholder={`${s.locality} site`} onChange={(e) => setName(e.target.value)} autoFocus /></label>
            <Workload cap={cap} booked={booked} onCap={setCap} onBooked={setBooked} />
            {valid(c, b) ? <p className="muted">Dispatch delay will be <b>{delay(c, b)} s</b>.</p>
              : <p className="error-text">Capacity 1–500; booked cannot exceed capacity.</p>}
          </div>
          <div className="btn-row">
            <button className="btn btn--primary" disabled={!ok || busy}
              onClick={() => onConfirm({ lat: pending.click[0], lon: pending.click[1], name: name.trim(), capacity_units: c, booked_units: b })}>
              <Icon name="check" size={16} /> {busy ? 'Adding…' : 'Add hub'}
            </button>
            <button className="btn" onClick={onCancel}>Cancel</button>
          </div>
        </>
      )}
      {!s && <p className="muted">Snapping to the nearest street…</p>}
    </div>
  );
}


/* ---------- Orders ---------- */

function OrderDot({ o, lg }: { o: Pick<Order, 'source'>; lg?: boolean }) {
  return <span className={`odot odot--${o.source}${lg ? ' odot--lg' : ''}`} aria-hidden="true" />;
}

function OrderList({ orders, hubs, onSelect }: { orders: Order[]; hubs: Hub[]; onSelect: (id: string) => void }) {
  const [filter, setFilter] = useState<string>('all');
  if (!orders.length) {
    return (
      <div className="empty empty--small">
        <div className="empty__icon"><Icon name="package" size={22} /></div>
        <h3>No orders yet</h3>
        <p>{hubs.length ? 'Generate a wave from the left panel, add one random order, or place one on the map with O.'
          : 'Add a hub first. Orders must be within 5 km of a hub by road.'}</p>
      </div>
    );
  }
  const shown = filter === 'all' ? orders : orders.filter((o) => filter in o.reach);
  const units = orders.reduce((s, o) => s + o.units, 0);
  const overlap = orders.filter((o) => Object.keys(o.reach).length > 1).length;
  const avgHandover = Math.round(orders.reduce((s, o) => s + o.handover_s, 0) / orders.length);
  return (
    <>
      <div className="metrics">
        <div><span>Parcel units</span><b>{units}</b></div>
        <div><span>Avg. handover</span><b>{Math.round(avgHandover / 6) / 10}<small>min</small></b></div>
        <div title="Orders that more than one hub can reach"><span>Shared reach</span><b>{overlap}<small>/{orders.length}</small></b></div>
      </div>
      <div className="table-tools">
        <label className="select-sm">
          <span>Reachable from</span>
          <select value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value="all">Any hub</option>
            {hubs.map((h) => <option key={h.id} value={h.id}>{h.id} · {h.name}</option>)}
          </select>
        </label>
        <span className="muted small">{shown.length} shown</span>
      </div>
      <div className="otable" role="table" aria-label="Orders">
        <div className="otable__head" role="row">
          <span role="columnheader">Order</span><span role="columnheader">Area</span>
          <span role="columnheader" className="num">Units</span><span role="columnheader" className="num" title="Handover minutes">Min</span>
          <span role="columnheader" className="num">From</span>
        </div>
        {shown.map((o) => (
          <button key={o.id} role="row" className="otable__row" onClick={() => onSelect(o.id)}>
            <span role="cell" className="otable__id"><OrderDot o={o} />{o.id}</span>
            <span role="cell" className="otable__area">{o.locality}</span>
            <span role="cell" className="num"><span className="units">{o.units}</span></span>
            <span role="cell" className="num">{(o.handover_s / 60).toFixed(1)}</span>
            <span role="cell" className="num otable__from">{o.generated_from ?? 'pin'}<em>{km(o.distance_m)}</em></span>
          </button>
        ))}
      </div>
    </>
  );
}

function OrderInspector({ o, hubs, readOnly, busy, onClose, onRemove, onSelectHub }: {
  o: Order; hubs: Hub[]; readOnly: boolean; busy: boolean; onClose: () => void; onRemove: (o: Order) => void; onSelectHub: (id: string) => void;
}) {
  const reach = Object.entries(o.reach).sort((a, b) => a[1] - b[1]);
  return (
    <div className="detail">
      <div className="panel-head panel-head--row">
        <div className="title-with-badge">
          <OrderDot o={o} lg />
          <div>
            <span className="overline">{o.id} · {o.source_label}</span>
            <h2>{o.locality}</h2>
          </div>
        </div>
        <button className="icon-btn" onClick={onClose} aria-label="Close"><Icon name="close" size={16} /></button>
      </div>

      <div className="metrics">
        <div><span>Parcels</span><b>{o.units}<small>unit{o.units > 1 ? 's' : ''}</small></b></div>
        <div><span>Handover</span><b>{Math.round(o.handover_s / 6) / 10}<small>min</small></b></div>
        <div><span>{o.generated_from ? 'From hub' : 'Nearest hub'}</span><b>{(o.distance_m / 1000).toFixed(1)}<small>km</small></b></div>
      </div>

      <div className="card">
        <div className="card__head"><h3>Address</h3><span className="tag">Synthetic</span></div>
        <p className="address">{o.address}</p>
      </div>

      <div className="card">
        <div className="card__head"><h3>Hubs within 5 km by road</h3><span className="muted">{reach.length}</span></div>
        <ul className="reach">
          {reach.map(([hid, m]) => {
            const h = hubs.find((x) => x.id === hid);
            const own = hid === o.generated_from;
            return (
              <li key={hid}>
                <button onClick={() => onSelectHub(hid)}>
                  {h ? <Badge hub={h} /> : <span className="badge" />}
                  <span className="reach__main">
                    <b>{h?.name ?? hid}</b>
                    <em>{own ? 'Generated this order' : `${hid}`}</em>
                  </span>
                  <span className="reach__dist">
                    <span className="reach__bar"><i className={own ? 'own' : ''} style={{ width: `${(m / 5000) * 100}%` }} /></span>
                    <em>{km(m)}</em>
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
        <p className="muted small">Directed road distance from the hub, following one-way streets. The solver will choose the serving hub in Phase 3.</p>
      </div>

      <div className="card">
        <div className="card__head"><h3>Details</h3></div>
        <dl>
          <Kv label="Coordinates"><span className="mono">{o.lat.toFixed(5)}, {o.lon.toFixed(5)}</span></Kv>
          <Kv label="Road node">#{o.node_id}</Kv>
          {o.source === 'synthetic' && <Kv label="Generated">seed {o.seed}, draw #{(o.index ?? 0) + 1}</Kv>}
          {o.generated_from_removed && <Kv label="Note">Its generating hub was removed</Kv>}
          {o.snap_m != null && <Kv label="Snapped">{Math.round(o.snap_m)} m to street</Kv>}
        </dl>
      </div>

      <div className="btn-row">
        <button className="btn btn--danger" disabled={readOnly || busy} onClick={() => onRemove(o)}><Icon name="trash" size={15} /> Remove order</button>
      </div>
    </div>
  );
}

function OrderPlaceForm({ pending, hubs, busy, onConfirm, onCancel }: {
  pending: Pending; hubs: Hub[]; busy: boolean; onConfirm: (units: number, handover: number) => void; onCancel: () => void;
}) {
  const s = pending.snap;
  const [units, setUnits] = useState(1);
  const [handover, setHandover] = useState('180');
  const h = Number(handover);
  const hOk = Number.isInteger(h) && h >= 60 && h <= 600;
  const reach = Object.entries(s?.reach ?? {}).sort((a, b) => a[1] - b[1]);
  return (
    <div className="detail">
      <div className="panel-head panel-head--row">
        <div>
          <span className="overline">New order</span>
          <h2>{!s ? 'Checking location…' : s.locality ?? 'Outside the study area'}</h2>
        </div>
        <button className="icon-btn" onClick={onCancel} aria-label="Cancel"><Icon name="close" size={16} /></button>
      </div>
      {s && !s.ok && (
        <div className="callout callout--error" role="alert">
          <div className="callout__head"><Icon name="alert" size={15} /> Can't place an order here</div>
          <p>{s.message}. Click another street on the map.</p>
        </div>
      )}
      {!s && <p className="muted">Snapping to the nearest street and measuring road distance…</p>}
      {s?.ok && (
        <>
          <div className="card">
            <div className="card__head"><h3>Reachable from</h3><span className="muted">{reach.length} hub{reach.length > 1 ? 's' : ''}</span></div>
            <ul className="reach reach--compact">
              {reach.map(([hid, m]) => {
                const hub = hubs.find((x) => x.id === hid);
                return (
                  <li key={hid}><span className="reach__static">
                    {hub && <Badge hub={hub} />}
                    <span className="reach__main"><b>{hub?.name ?? hid}</b></span>
                    <span className="reach__dist"><span className="reach__bar"><i style={{ width: `${(m / 5000) * 100}%` }} /></span><em>{km(m)}</em></span>
                  </span></li>
                );
              })}
            </ul>
            <p className="muted small">Moved {Math.round(s.snap_m ?? 0)} m to the nearest street.</p>
          </div>
          <div className="card form">
            <div className="field">
              <span>Parcel units</span>
              <div className="segmented" role="radiogroup" aria-label="Parcel units">
                {[1, 2, 3].map((u) => <button key={u} role="radio" aria-checked={units === u} className={units === u ? 'is-on' : ''} onClick={() => setUnits(u)}>{u}</button>)}
              </div>
            </div>
            <label className="field"><span>Handover time</span>
              <div className="input-wrap"><input inputMode="numeric" value={handover} onChange={(e) => setHandover(e.target.value.replace(/\D/g, ''))} aria-invalid={!hOk} /><em>seconds</em></div>
            </label>
            {!hOk && <p className="error-text">Handover must be 60–600 seconds.</p>}
          </div>
          <div className="btn-row">
            <button className="btn btn--accent" disabled={!hOk || busy} onClick={() => onConfirm(units, h)}><Icon name="check" size={16} /> {busy ? 'Adding…' : 'Add order'}</button>
            <button className="btn" onClick={onCancel}>Cancel</button>
          </div>
        </>
      )}
    </div>
  );
}

/* ---------- Inspector ---------- */

function Inspector(p: Props & { hub: Hub }) {
  const h = p.hub;
  const [name, setName] = useState(h.name);
  const [cap, setCap] = useState(String(h.capacity_units));
  const [booked, setBooked] = useState(String(h.booked_units));
  useEffect(() => { setName(h.name); setCap(String(h.capacity_units)); setBooked(String(h.booked_units)); }, [h]);
  const c = Number(cap), b = Number(booked);
  const ok = valid(c, b) && name.trim().length > 0;
  const changed = c !== h.capacity_units || b !== h.booked_units || name.trim() !== h.name;
  const prov = h.provenance;

  return (
    <div className="detail">
      <div className="panel-head panel-head--row">
        <div className="title-with-badge">
          <Badge hub={h} size="lg" />
          <div>
            <span className="overline">{h.id} · {h.source_label}</span>
            <h2>{h.name}</h2>
          </div>
        </div>
        <button className="icon-btn" onClick={() => p.onSelect(null)} aria-label="Close"><Icon name="close" size={16} /></button>
      </div>

      <div className="metrics">
        <div><span>Free</span><b className="pos">{h.free_units}</b></div>
        <div><span>Booked</span><b>{h.booked_units}</b></div>
        <div><span>Dispatch</span><b>{h.dispatch_delay_s}<small>s</small></b></div>
      </div>

      <div className="card">
        <div className="card__head"><h3>Capacity</h3><span className="muted">{h.capacity_units} units per wave</span></div>
        <div className="meter meter--lg" aria-hidden="true"><i style={{ width: pct(h.activity_ratio) }} /></div>
        <div className="meter__legend"><span><i className="sw sw--booked" />Booked {pct(h.activity_ratio)}</span><span><i className="sw sw--free" />Free {pct(1 - h.activity_ratio)}</span></div>
        <p className="formula">Dispatch delay = ⌈60 s + 150 s × {h.activity_ratio.toFixed(2)}⌉ = <b>{h.dispatch_delay_s} s</b></p>
      </div>

      <div className="card">
        <div className="card__head">
          <h3>5 km road reach</h3>
          <label className="switch"><input type="checkbox" checked={p.showCatchment} onChange={(e) => p.onToggleCatchment(e.target.checked)} /><span aria-hidden="true" /><em className="sr">Show on map</em></label>
        </div>
        {!p.showCatchment ? <p className="muted">Hidden on the map.</p>
          : p.catchmentLoading || !p.catchment ? <p className="muted">Measuring road distances…</p> : (
            <>
              <p className="muted">Streets a driver can reach within 5 km, following one-way rules.</p>
              <div className="bands">
                {p.catchment.segments.map((n, i) => {
                  const max = Math.max(...p.catchment!.segments);
                  return (
                    <div key={i} className="band">
                      <span>{i}–{i + 1} km</span>
                      <span className="band__bar"><i style={{ width: `${(n / max) * 100}%`, background: BAND_COLORS[i] }} /></span>
                      <em>{n.toLocaleString()}</em>
                    </div>
                  );
                })}
              </div>
              <p className="muted small">{p.catchment.nodes_reached.toLocaleString()} intersections reachable</p>
              {p.orders.length > 0 && (
                <p className="reach-orders">
                  <Icon name="package" size={14} />
                  <span><b>{p.orders.filter((o) => h.id in o.reach).length}</b> of {p.orders.length} orders within 5 km
                    · <b>{p.orders.filter((o) => o.generated_from === h.id).length}</b> generated here</span>
                </p>
              )}
            </>
          )}
      </div>

      <div className="card">
        <div className="card__head"><h3>Location</h3></div>
        <dl>
          <Kv label="Area">{h.locality}</Kv>
          <Kv label="Street type">{roads(h.road_classes)}</Kv>
          <Kv label="Coordinates"><span className="mono">{h.lat.toFixed(5)}, {h.lon.toFixed(5)}</span></Kv>
          {h.snap_m > 0 && <Kv label="Snapped">{Math.round(h.snap_m)} m to street</Kv>}
        </dl>
      </div>

      {prov?.publisher && (
        <div className="card">
          <div className="card__head"><h3>Source</h3></div>
          <dl>
            <Kv label="Publisher">{prov.publisher}</Kv>
            <Kv label="Date">{prov.source_date}</Kv>
            <Kv label="Role">{h.role.replace('_', ' ')}{prov.verified_role ? ' · verified' : ''}</Kv>
            {prov.accuracy_m != null && <Kv label="Accuracy">±{prov.accuracy_m} m</Kv>}
          </dl>
          {prov.source_url && <a className="ext" href={prov.source_url} target="_blank" rel="noopener noreferrer"><Icon name="link" size={14} /> View source</a>}
        </div>
      )}

      <div className="card form">
        <div className="card__head"><h3>Edit</h3></div>
        <label className="field"><span>Name</span><input value={name} maxLength={80} disabled={p.readOnly} onChange={(e) => setName(e.target.value)} /></label>
        <Workload cap={cap} booked={booked} onCap={setCap} onBooked={setBooked} disabled={p.readOnly} />
        {!valid(c, b) && <p className="error-text">Capacity 1–500; booked cannot exceed capacity.</p>}
        {valid(c, b) && changed && <p className="muted">New dispatch delay: <b>{delay(c, b)} s</b></p>}
        <div className="btn-row">
          <button className="btn btn--primary" disabled={!ok || !changed || p.readOnly || p.busy} onClick={() => p.onEdit(h, c, b, name.trim())}>Save changes</button>
          <button className="btn btn--danger" disabled={p.readOnly || p.busy} onClick={() => p.onRemove(h)}><Icon name="trash" size={15} /> Remove</button>
        </div>
      </div>
    </div>
  );
}

export default function DetailPanel(p: Props) {
  return (
    <aside className="panel panel--right" aria-label="Hub details">
      <div className="panel__scroll panel__scroll--pad">
        {p.pending ? (p.pending.kind === 'order'
          ? <OrderPlaceForm key={p.pending.click.join(',')} pending={p.pending} hubs={p.hubs} busy={p.busy} onConfirm={p.onConfirmOrder} onCancel={p.onCancelPlace} />
          : <PlaceForm key={p.pending.click.join(',')} pending={p.pending} busy={p.busy} onConfirm={p.onConfirmPlace} onCancel={p.onCancelPlace} />)
          : p.selected ? <Inspector {...p} hub={p.selected} />
            : p.selectedOrder ? <OrderInspector o={p.selectedOrder} hubs={p.hubs} readOnly={p.readOnly} busy={p.busy}
              onClose={() => p.onSelectOrder(null)} onRemove={p.onRemoveOrder} onSelectHub={(id) => p.onSelect(id)} />
              : (
                <>
                  <div className="seg-tabs" role="tablist" aria-label="List">
                    <button role="tab" aria-selected={p.tab === 'hubs'} className={p.tab === 'hubs' ? 'is-on' : ''} onClick={() => p.onTab('hubs')}>
                      Hubs <em>{p.hubs.length}</em>
                    </button>
                    <button role="tab" aria-selected={p.tab === 'orders'} className={p.tab === 'orders' ? 'is-on' : ''} onClick={() => p.onTab('orders')}>
                      Orders <em>{p.orders.length}</em>
                    </button>
                  </div>
                  {p.tab === 'hubs'
                    ? <HubList hubs={p.hubs} coverage={p.coverage} onSelect={p.onSelect} onStartPlacing={p.onStartPlacing} readOnly={p.readOnly} />
                    : <OrderList orders={p.orders} hubs={p.hubs} onSelect={(id) => p.onSelectOrder(id)} />}
                </>
              )}
      </div>
    </aside>
  );
}
