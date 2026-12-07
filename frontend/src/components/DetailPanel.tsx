import { useEffect, useState, type ReactNode } from 'react';
import type { Catchment, Coverage, Hub, NewHub } from '../api';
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
}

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
      <div className="panel-head panel-head--row">
        <div>
          <h2>Hubs</h2>
          <p>Select one to see capacity and road reach.</p>
        </div>
        <span className="count-chip">{hubs.length}</span>
      </div>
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
        {p.pending ? <PlaceForm key={p.pending.click.join(',')} pending={p.pending} busy={p.busy} onConfirm={p.onConfirmPlace} onCancel={p.onCancelPlace} />
          : p.selected ? <Inspector {...p} hub={p.selected} />
            : <HubList hubs={p.hubs} coverage={p.coverage} onSelect={p.onSelect} onStartPlacing={p.onStartPlacing} readOnly={p.readOnly} />}
      </div>
    </aside>
  );
}
