import { useEffect, useRef, useState } from 'react';
import type { HubRequest, OrderRequest, RevisionSummary, Scenario, ScenarioSummary, SourceFile } from '../api';
import type { Tool } from '../map/MapView';
import { Icon } from './icons';

type Mode = 'random' | 'curated' | 'upload';
export const MAX_HUBS = 10;
export const MAX_ORDERS = 200;

interface Props {
  scenario: Scenario | null;
  title: string;
  readOnly: boolean;
  busy: boolean;
  tool: Tool;
  sources: SourceFile[] | null;
  revisions: RevisionSummary[];
  recent: ScenarioSummary[];
  onTool: (t: Tool) => void;
  onReplace: (req: HubRequest) => void;
  onOrders: (req: OrderRequest) => void;
  onClearOrders: () => void;
  onNewScenario: (req: HubRequest) => void;
  onOpenRevision: (rev: number) => void;
  onOpenScenario: (id: string) => void;
  onRenameScenario: (id: string, title: string) => void;
  onDeleteScenario: (id: string) => void;
  onError: (msg: string) => void;
}

function describeOp(op: string) {
  const [kind, detail] = op.split(':');
  switch (kind) {
    case 'create': return detail === 'empty' ? 'Started blank' : detail === 'random' ? 'Generated hubs' : 'Imported hubs';
    case 'hubs': return detail === 'empty' ? 'Cleared hubs' : detail === 'random' ? 'Regenerated hubs' : 'Imported hubs';
    case 'add': return 'Placed a hub';
    case 'orders': return detail === 'generate' ? 'Generated orders' : detail === 'append' ? 'Added a random order'
      : detail === 'manual' ? 'Placed an order' : detail === 'clear' ? 'Cleared orders' : 'Changed orders';
    case 'remove': return `Removed ${detail}`;
    case 'edit': return `Edited ${detail}`;
    case 'restore': return `Restored ${detail.replace('r', 'revision ')}`;
    default: return op;
  }
}

const clock = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
function ago(iso: string) {
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(iso).toLocaleDateString([], { day: 'numeric', month: 'short' });
}

/* ---------- Scenario switcher with rename and delete ---------- */

function ScenarioMenu(p: Props) {
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState('');
  const [confirm, setConfirm] = useState<string | null>(null);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) { setOpen(false); setConfirm(null); setEditing(null); } };
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') { setOpen(false); setConfirm(null); setEditing(null); } };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc); };
  }, [open]);

  const current = p.scenario?.scenario_id;
  const save = (id: string) => {
    const t = draft.trim();
    if (t && t !== p.recent.find((r) => r.id === id)?.title) p.onRenameScenario(id, t);
    setEditing(null);
  };

  return (
    <div className="switcher" ref={box}>
      <button className="switcher__btn" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-haspopup="menu">
        <span className="switcher__label">Scenario</span>
        <span className="switcher__title">{p.title}</span>
        <span className="switcher__meta">
          {p.scenario ? `${p.scenario.hubs.length} hubs · ${p.scenario.orders.length} orders · revision ${p.scenario.revision}${p.readOnly ? ` of ${p.scenario.latest_revision}` : ''}` : 'Loading…'}
        </span>
        <span className="switcher__chev"><Icon name="chevronDown" size={16} /></span>
      </button>

      {open && (
        <div className="menu" role="menu">
          <div className="menu__head">
            <span>{p.recent.length} saved scenario{p.recent.length === 1 ? '' : 's'}</span>
          </div>
          <ul className="menu__list">
            {p.recent.map((s) => {
              const isCurrent = s.id === current;
              if (confirm === s.id) {
                return (
                  <li key={s.id} className="menu__confirm">
                    <p>Delete <b>{s.title}</b>? Its {s.latest_revision} revision{s.latest_revision === 1 ? '' : 's'} will be removed for good.</p>
                    <div>
                      <button className="btn btn--sm" onClick={() => setConfirm(null)}>Cancel</button>
                      <button className="btn btn--sm btn--danger-solid" onClick={() => { setConfirm(null); p.onDeleteScenario(s.id); }}>Delete</button>
                    </div>
                  </li>
                );
              }
              if (editing === s.id) {
                return (
                  <li key={s.id} className="menu__edit">
                    <input autoFocus value={draft} maxLength={80} onChange={(e) => setDraft(e.target.value)}
                      onKeyDown={(e) => { if (e.key === 'Enter') save(s.id); if (e.key === 'Escape') { e.stopPropagation(); setEditing(null); } }}
                      onBlur={() => save(s.id)} aria-label="Scenario name" />
                  </li>
                );
              }
              return (
                <li key={s.id} className={isCurrent ? 'is-current' : ''}>
                  <button className="menu__item" role="menuitem" onClick={() => { setOpen(false); if (!isCurrent) p.onOpenScenario(s.id); }}>
                    <span className="menu__dot" />
                    <span className="menu__text"><b>{s.title}</b><em>{s.hub_count} hubs{s.order_count ? ` · ${s.order_count} orders` : ''} · {ago(s.updated_at)}</em></span>
                  </button>
                  <span className="menu__actions">
                    <button title="Rename" aria-label={`Rename ${s.title}`} onClick={() => { setDraft(s.title); setEditing(s.id); }}><Icon name="pencil" size={14} /></button>
                    <button title="Delete" aria-label={`Delete ${s.title}`} className="danger" onClick={() => setConfirm(s.id)}><Icon name="trash" size={14} /></button>
                  </span>
                </li>
              );
            })}
          </ul>
          <div className="menu__foot">
            <button onClick={() => { setOpen(false); p.onNewScenario({ mode: 'empty' }); }}><Icon name="plus" size={15} /> New blank scenario</button>
          </div>
        </div>
      )}
    </div>
  );
}

/* ---------- Sidebar ---------- */

export default function Sidebar(p: Props) {
  const [mode, setMode] = useState<Mode>('random');
  const [seed, setSeed] = useState(String(p.scenario?.seed ?? 375));
  const [count, setCount] = useState(6);
  const [sourceName, setSourceName] = useState('');
  const [upload, setUpload] = useState<{ name: string; rows: unknown[] } | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const [orderSeed, setOrderSeed] = useState(String(p.scenario?.demand?.seed ?? p.scenario?.seed ?? 375));
  const [orderCount, setOrderCount] = useState('30');

  const seedNum = Number(seed);
  const seedOk = Number.isInteger(seedNum) && seedNum >= 1 && seedNum <= 999_999;
  const source = sourceName || p.sources?.[0]?.name || '';
  const req: HubRequest | null =
    mode === 'random' ? (seedOk ? { mode, seed: seedNum, count } : null)
      : mode === 'curated' ? (source ? { mode, source_name: source } : null)
        : upload ? { mode, rows: upload.rows } : null;

  const hubCount = p.scenario?.hubs.length ?? 0;
  const full = hubCount >= MAX_HUBS;
  const rejected = p.scenario?.source.rejected ?? [];
  const oSeed = Number(orderSeed);
  const oCount = Number(orderCount);
  const orderSeedOk = Number.isInteger(oSeed) && oSeed >= 1 && oSeed <= 999_999;
  const orderCountOk = orderCount !== '' && Number.isInteger(oCount) && oCount >= 0 && oCount <= MAX_ORDERS;
  const orders = p.scenario?.orders ?? [];
  const demand = p.scenario?.demand;
  const noHubs = hubCount === 0;
  const orderLocked = p.readOnly || p.busy || !p.scenario;

  const readFile = async (file?: File) => {
    if (!file) return;
    try {
      const rows = JSON.parse(await file.text());
      if (!Array.isArray(rows)) throw new Error('The file must contain a JSON array of sites.');
      setUpload({ name: file.name, rows });
    } catch (e) {
      setUpload(null);
      p.onError(e instanceof Error ? e.message : 'Could not read that file.');
    }
  };

  return (
    <aside className="panel panel--left" aria-label="Scenario controls">
      <ScenarioMenu {...p} />

      <div className="panel__scroll">
        <section className="block">
          <button className={`cta${p.tool === 'add' ? ' is-on' : ''}`} disabled={p.readOnly || (full && p.tool !== 'add')}
            onClick={() => p.onTool(p.tool === 'add' ? 'select' : 'add')} aria-pressed={p.tool === 'add'}>
            <span className="cta__icon"><Icon name={p.tool === 'add' ? 'close' : 'target'} size={18} /></span>
            <span className="cta__text">
              <b>{p.tool === 'add' ? 'Placing hubs…' : 'Place hub on map'}</b>
              <em>{full ? `Limit of ${MAX_HUBS} hubs reached` : p.tool === 'add' ? 'Click a street · Esc to stop' : 'Click any street to add a hub'}</em>
            </span>
            <kbd>{p.tool === 'add' ? 'Esc' : 'A'}</kbd>
          </button>
          <div className="capacity-bar" aria-label={`${hubCount} of ${MAX_HUBS} hubs used`}>
            {Array.from({ length: MAX_HUBS }, (_, i) => <i key={i} className={i < hubCount ? 'on' : ''} />)}
          </div>
          <p className="capacity-text">{hubCount} of {MAX_HUBS} hub slots used</p>
        </section>

        <section className="block">
          <h3 className="block__title">Generate hubs</h3>
          <div className="tabs" role="tablist" aria-label="Hub source">
            {([['random', 'Random', 'dice'], ['curated', 'Library', 'folder'], ['upload', 'Upload', 'upload']] as const).map(([m, label, icon]) => (
              <button key={m} role="tab" aria-selected={mode === m} className={mode === m ? 'is-on' : ''} onClick={() => setMode(m)}>
                <Icon name={icon} size={14} /> {label}
              </button>
            ))}
          </div>

          {mode === 'random' && (
            <div className="form">
              <div className="row2">
                <label className="field">
                  <span>Seed</span>
                  <div className="input-wrap">
                    <input inputMode="numeric" value={seed} aria-invalid={!seedOk} onChange={(e) => setSeed(e.target.value.replace(/\D/g, ''))} />
                    <button className="input-btn" title="Random seed" aria-label="Random seed"
                      onClick={() => setSeed(String(1 + Math.floor(Math.random() * 999_998)))}><Icon name="dice" size={15} /></button>
                  </div>
                </label>
                <div className="field">
                  <span id="count-label">Hubs</span>
                  <div className="stepper" role="group" aria-labelledby="count-label">
                    <button aria-label="Fewer" onClick={() => setCount((c) => Math.max(1, c - 1))} disabled={count <= 1}><Icon name="minus" size={14} /></button>
                    <output>{count}</output>
                    <button aria-label="More" onClick={() => setCount((c) => Math.min(MAX_HUBS, c + 1))} disabled={count >= MAX_HUBS}><Icon name="plus" size={14} /></button>
                  </div>
                </div>
              </div>
              {!seedOk && <p className="error-text">Seed must be a whole number from 1 to 999,999.</p>}
            </div>
          )}

          {mode === 'curated' && (
            <div className="form">
              {p.sources === null ? <p className="muted">Loading…</p> : p.sources.length === 0 ? (
                <p className="muted">No location files in the library.</p>
              ) : (
                <label className="field">
                  <span>Location file</span>
                  <select value={source} onChange={(e) => setSourceName(e.target.value)}>
                    {p.sources.map((s) => <option key={s.name} value={s.name}>{s.name.replaceAll('-', ' ')} ({s.rows})</option>)}
                  </select>
                </label>
              )}
            </div>
          )}

          {mode === 'upload' && (
            <div className="form">
              <button className="drop" onClick={() => fileRef.current?.click()} onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => { e.preventDefault(); readFile(e.dataTransfer.files[0]); }}>
                <span className="drop__icon"><Icon name="upload" size={18} /></span>
                <b>{upload ? upload.name : 'Drop a JSON file'}</b>
                <span>{upload ? `${upload.rows.length} rows ready` : 'or click to browse'}</span>
              </button>
              <input ref={fileRef} type="file" accept=".json,application/json" hidden onChange={(e) => readFile(e.target.files?.[0])} />
              <details className="help">
                <summary>File format</summary>
                <p>A JSON array. Each site needs <code>name</code>, <code>lat</code>, <code>lon</code>, <code>role</code>, <code>publisher</code>, <code>source_url</code> (https) and <code>source_date</code> (YYYY-MM-DD).</p>
              </details>
            </div>
          )}

          <div className="btn-row">
            <button className="btn btn--primary" disabled={!req || p.busy || !p.scenario || p.readOnly} onClick={() => req && p.onReplace(req)}>
              {p.busy ? 'Working…' : 'Replace hubs'}
            </button>
            <button className="btn" disabled={!req || p.busy} onClick={() => req && p.onNewScenario(req)}>As new scenario</button>
          </div>

          {rejected.length > 0 && (
            <div className="callout callout--warn" role="status">
              <div className="callout__head"><Icon name="alert" size={15} /> {rejected.length} row{rejected.length > 1 ? 's' : ''} skipped</div>
              <ul>{rejected.map((r) => <li key={r.row}><b>{r.name}</b><span>{r.message}</span></li>)}</ul>
            </div>
          )}
        </section>

        <section className="block">
          <div className="block__row">
            <h3 className="block__title">Orders</h3>
            {orders.length > 0 && <span className="pill">{orders.length} · {orders.reduce((s, o) => s + o.units, 0)} units</span>}
          </div>
          {noHubs ? (
            <p className="hint-box"><Icon name="info" size={15} /> Orders must be within 5 km of a hub by road. Add a hub first.</p>
          ) : (
            <div className="form">
              <div className="row2">
                <label className="field">
                  <span>Seed</span>
                  <div className="input-wrap">
                    <input inputMode="numeric" value={orderSeed} aria-invalid={!orderSeedOk} onChange={(e) => setOrderSeed(e.target.value.replace(/\D/g, ''))} />
                    <button className="input-btn" title="Random seed" aria-label="Random order seed"
                      onClick={() => setOrderSeed(String(1 + Math.floor(Math.random() * 999_998)))}><Icon name="dice" size={15} /></button>
                  </div>
                </label>
                <label className="field">
                  <span>Orders</span>
                  <div className="input-wrap">
                    <input inputMode="numeric" value={orderCount} aria-invalid={!orderCountOk} onChange={(e) => setOrderCount(e.target.value.replace(/\D/g, '').slice(0, 3))} />
                    <em>of {MAX_ORDERS}</em>
                  </div>
                </label>
              </div>
              {(!orderSeedOk || !orderCountOk) && <p className="error-text">Seed 1–999,999 and 0–{MAX_ORDERS} orders.</p>}
              <button className="btn btn--accent" disabled={orderLocked || !orderSeedOk || !orderCountOk}
                onClick={() => p.onOrders({ operation: 'generate', seed: oSeed, count: oCount })}>
                <Icon name="package" size={15} /> {orders.length ? 'Regenerate wave' : 'Generate wave'}
              </button>
              <div className="btn-row btn-row--tight">
                <button className="btn" disabled={orderLocked || orders.length >= MAX_ORDERS} onClick={() => p.onOrders({ operation: 'append', seed: orderSeedOk ? oSeed : undefined })}>
                  <Icon name="plus" size={14} /> Random order
                </button>
                <button className={`btn${p.tool === 'order' ? ' btn--on' : ''}`} disabled={p.readOnly || orders.length >= MAX_ORDERS} aria-pressed={p.tool === 'order'}
                  onClick={() => p.onTool(p.tool === 'order' ? 'select' : 'order')}>
                  <Icon name="target" size={14} /> {p.tool === 'order' ? 'Placing…' : 'Place on map'}
                </button>
              </div>
              {demand && (demand.requested > 0 || orders.length > 0) && (
                <div className="demand-meta">
                  <span>Seed <b>{demand.seed ?? '—'}</b></span>
                  <span>Requested <b>{demand.requested}</b></span>
                  <span>Accepted <b>{demand.accepted}</b></span>
                  <button className="link-btn" disabled={orderLocked || !orders.length} onClick={p.onClearOrders}>Clear all</button>
                </div>
              )}
            </div>
          )}
        </section>

        <section className="block block--last">
          <h3 className="block__title">History</h3>
          <ol className="timeline">
            {p.revisions.map((r) => {
              const current = r.revision === p.scenario?.revision;
              return (
                <li key={r.revision}>
                  <button className={current ? 'is-current' : ''} aria-current={current} onClick={() => p.onOpenRevision(r.revision)}>
                    <span className="timeline__dot" />
                    <span className="timeline__text"><b>{describeOp(r.op)}</b><em>{r.hub_count} hubs{r.order_count ? ` · ${r.order_count} orders` : ''} · {clock(r.created_at)}</em></span>
                    <span className="timeline__rev">#{r.revision}</span>
                  </button>
                </li>
              );
            })}
          </ol>
        </section>
      </div>
    </aside>
  );
}
