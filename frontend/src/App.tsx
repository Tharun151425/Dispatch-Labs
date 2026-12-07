import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  api, ApiError, type Basemap, type Catchment, type ContextLayer, type Coverage, type Health, type Hub, type HubRequest,
  type NewHub, type Order, type OrderRequest, type RevisionSummary, type Scenario, type ScenarioSummary, type SourceFile,
} from './api';
import MapView, { BAND_COLORS, type Insets, type MapHandle, type Pending, type TileMode, type Tool } from './map/MapView';
import Sidebar, { MAX_HUBS } from './components/Sidebar';
import DetailPanel from './components/DetailPanel';
import { Icon } from './components/icons';

const DEMO: HubRequest = { mode: 'random', seed: 375, count: 6 };
const KIND_LABEL: Record<Hub['source'], string> = {
  synthetic: 'Generated', manual: 'Placed on map', proxy: 'Imported proxy', published: 'Published site',
};
const FLOATING: Insets = { top: 92, right: 392, bottom: 84, left: 372 };
const STACKED: Insets = { top: 0, right: 0, bottom: 0, left: 0 };

type Toast = { msg: string; tone: 'info' | 'error'; action?: { label: string; run: () => void } };

function setUrl(s: Scenario) {
  const q = new URLSearchParams({ s: s.scenario_id });
  if (s.revision !== s.latest_revision) q.set('r', String(s.revision));
  history.replaceState(null, '', `?${q}`);
}

const typing = (t: EventTarget | null) =>
  t instanceof HTMLElement && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable);

function useInsets() {
  const pick = () => (window.innerWidth > 960 ? FLOATING : STACKED);
  const [insets, setInsets] = useState<Insets>(pick);
  useEffect(() => {
    const on = () => setInsets((cur) => (pick() === cur ? cur : pick()));
    window.addEventListener('resize', on);
    return () => window.removeEventListener('resize', on);
  }, []);
  return insets;
}

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [basemap, setBasemap] = useState<Basemap | null>(null);
  const [context, setContext] = useState<ContextLayer | null>(null);
  const [fatal, setFatal] = useState<string | null>(null);
  const [sources, setSources] = useState<SourceFile[] | null>(null);
  const [recent, setRecent] = useState<ScenarioSummary[]>([]);
  const [scenario, setScenario] = useState<Scenario | null>(null);
  const [revisions, setRevisions] = useState<RevisionSummary[]>([]);
  const [coverage, setCoverage] = useState<Coverage | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [selectedOrder, setSelectedOrder] = useState<string | null>(null);
  const [rightTab, setRightTab] = useState<'hubs' | 'orders'>('hubs');
  const [tool, setTool] = useState<Tool>('select');
  const [pending, setPending] = useState<Pending | null>(null);
  const [showCatchment, setShowCatchment] = useState(true);
  const [catchment, setCatchment] = useState<Catchment | null>(null);
  const [catchLoading, setCatchLoading] = useState(false);
  const [tileMode, setTileMode] = useState<TileMode>('offline');
  const [tileOk, setTileOk] = useState(true);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState<Toast | null>(null);
  const [aboutOpen, setAboutOpen] = useState(false);
  const insets = useInsets();
  const mapApi = useRef<MapHandle>(null);
  const token = useRef(0);
  const snapToken = useRef(0);
  const catchToken = useRef(0);
  const covToken = useRef(0);
  const catchCache = useRef(new Map<number, Catchment>());

  const notify = useCallback((msg: string, tone: Toast['tone'] = 'info', action?: Toast['action']) => setToast({ msg, tone, action }), []);
  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), toast.action ? 8000 : 4000);
    return () => clearTimeout(t);
  }, [toast]);

  const refreshLists = useCallback(async (sid?: string) => {
    const [list, revs] = await Promise.all([api.scenarios(), sid ? api.revisions(sid) : Promise.resolve(null)]);
    setRecent(list.scenarios);
    if (revs) setRevisions(revs.revisions);
    return list.scenarios;
  }, []);

  /** Apply a scenario only if it answers the latest request; older responses are dropped. */
  const show = useCallback(async (load: () => Promise<Scenario>, select?: string | null) => {
    const mine = ++token.current;
    const s = await load();
    if (mine !== token.current) return null;
    setScenario(s);
    setUrl(s);
    setSelected((cur) => (select !== undefined ? select : s.hubs.some((h) => h.id === cur) ? cur : null));
    setSelectedOrder((cur) => (s.orders.some((o) => o.id === cur) ? cur : null));
    await refreshLists(s.scenario_id);
    return s;
  }, [refreshLists]);

  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const [h, b] = await Promise.all([api.health(), api.basemap()]);
        if (!live) return;
        setHealth(h);
        setBasemap(b);
        api.sources().then((r) => setSources(r.sources)).catch(() => setSources([]));
        const q = new URLSearchParams(location.search);
        const sid = q.get('s');
        const rev = Number(q.get('r')) || undefined;
        const list = await api.scenarios();
        if (!live) return;
        if (sid) await show(() => api.scenario(sid, rev)).catch(() => show(() => api.create(DEMO, 'Demo · seed 375')));
        else if (list.scenarios.length) await show(() => api.scenario(list.scenarios[0].id));
        else await show(() => api.create(DEMO, 'Demo · seed 375'));
        api.context().then((c) => live && setContext(c)).catch(() => undefined);
      } catch (e) {
        if (live) setFatal(e instanceof Error ? e.message : String(e));
      }
    })();
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const readOnly = !!scenario && scenario.revision !== scenario.latest_revision;
  const selectedHub = useMemo(() => scenario?.hubs.find((h) => h.id === selected) ?? null, [scenario, selected]);
  const orderSel = useMemo(() => scenario?.orders.find((o) => o.id === selectedOrder) ?? null, [scenario, selectedOrder]);
  const pickHub = useCallback((id: string | null) => { setPending(null); setSelected(id); if (id) setSelectedOrder(null); }, []);
  const pickOrder = useCallback((id: string | null) => {
    setPending(null); setSelectedOrder(id);
    if (id) { setSelected(null); setRightTab('orders'); }
  }, []);
  const title = recent.find((r) => r.id === scenario?.scenario_id)?.title ?? 'Scenario';

  // Network reach for the KPI strip.
  useEffect(() => {
    if (!scenario) return;
    const mine = ++covToken.current;
    api.coverage(scenario.scenario_id, scenario.revision)
      .then((c) => mine === covToken.current && setCoverage(c))
      .catch(() => mine === covToken.current && setCoverage(null));
  }, [scenario]);

  useEffect(() => {
    if (!selectedHub || !showCatchment || !scenario) { setCatchment(null); return; }
    const hit = catchCache.current.get(selectedHub.node_id);
    if (hit) { setCatchment(hit); setCatchLoading(false); return; }
    const mine = ++catchToken.current;
    setCatchLoading(true);
    setCatchment(null);
    api.catchment(scenario.scenario_id, selectedHub.id, scenario.revision)
      .then((c) => { catchCache.current.set(selectedHub.node_id, c); if (mine === catchToken.current) setCatchment(c); })
      .catch((e) => mine === catchToken.current && notify(e.message, 'error'))
      .finally(() => mine === catchToken.current && setCatchLoading(false));
  }, [selectedHub, showCatchment, scenario, notify]);

  const changeTool = useCallback((t: Tool) => {
    setTool(t);
    setPending(null);
    if (t !== 'select') { setSelected(null); setSelectedOrder(null); }
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (typing(e.target) || e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === 'Escape') {
        if (aboutOpen) setAboutOpen(false);
        else if (pending) setPending(null);
        else if (tool !== 'select') setTool('select');
        else { setSelected(null); setSelectedOrder(null); }
      } else if ((e.key === 'a' || e.key === 'A') && !readOnly) {
        changeTool(tool === 'add' ? 'select' : 'add');
      } else if ((e.key === 'o' || e.key === 'O') && !readOnly) {
        changeTool(tool === 'order' ? 'select' : 'order');
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [pending, tool, readOnly, changeTool, aboutOpen]);

  const run = async (work: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await work();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409 && scenario) {
        notify('This scenario changed elsewhere. Showing the latest version.', 'error');
        await show(() => api.scenario(scenario.scenario_id)).catch(() => undefined);
      } else {
        notify(e instanceof Error ? e.message : String(e), 'error');
      }
    } finally {
      setBusy(false);
    }
  };

  const place = async (lat: number, lon: number) => {
    if (!scenario || readOnly) return;
    const mine = ++snapToken.current;
    const kind = tool === 'order' ? 'order' : 'hub';
    setSelected(null);
    setSelectedOrder(null);
    setPending({ kind, click: [lat, lon], snap: null });
    try {
      const snap = await api.snap(lat, lon, scenario.scenario_id, scenario.revision, kind);
      if (mine === snapToken.current) setPending({ kind, click: [lat, lon], snap });
    } catch (e) {
      if (mine === snapToken.current) { setPending(null); notify(e instanceof Error ? e.message : String(e), 'error'); }
    }
  };

  const confirmPlace = (hub: NewHub) => run(async () => {
    if (!scenario) return;
    const before = new Set(scenario.hubs.map((h) => h.id));
    const s = await show(() => api.addHub(scenario.scenario_id, scenario.revision, hub));
    if (!s) return;
    const added = s.hubs.find((h) => !before.has(h.id));
    setPending(null);
    setTool('select');
    setSelected(added?.id ?? null);
    notify(`${added?.name ?? 'Hub'} added`);
  });

  /** Apply an order operation; select and announce the result. */
  const orderOp = (req: OrderRequest) => run(async () => {
    if (!scenario) return;
    const before = new Set(scenario.orders.map((o) => o.id));
    const s = await show(() => api.orders(scenario.scenario_id, scenario.revision, req));
    if (!s) return;
    const added = s.orders.filter((o) => !before.has(o.id));
    setRightTab('orders');
    if (req.operation === 'generate') {
      setSelectedOrder(null);
      notify(req.count === 0 ? 'Orders cleared' : `${s.orders.length} orders generated from seed ${req.seed}`);
    } else {
      setPending(null);
      if (req.operation === 'manual') setTool('select');
      setSelectedOrder(added[0]?.id ?? null);
      notify(`${added[0]?.id ?? 'Order'} added in ${added[0]?.locality ?? 'the study area'}`);
    }
  });

  const removeOrder = (o: Order) => run(async () => {
    if (!scenario) return;
    const from = scenario.revision;
    const sid = scenario.scenario_id;
    const s = await show(() => api.removeOrder(sid, o.id, from));
    if (!s) return;
    setSelectedOrder(null);
    notify(`${o.id} removed`, 'info', {
      label: 'Undo',
      run: () => run(async () => { await show(() => api.restore(sid, s.revision, from)); setSelectedOrder(o.id); setToast(null); }),
    });
  });

  const clearOrders = () => run(async () => {
    if (!scenario) return;
    const from = scenario.revision;
    const sid = scenario.scenario_id;
    const n = scenario.orders.length;
    const s = await show(() => api.clearOrders(sid, from));
    if (!s) return;
    setSelectedOrder(null);
    notify(`${n} orders cleared`, 'info', {
      label: 'Undo',
      run: () => run(async () => { await show(() => api.restore(sid, s.revision, from)); setToast(null); }),
    });
  });

  const replace = (req: HubRequest) => run(async () => {
    if (!scenario) return;
    const s = await show(() => api.replaceHubs(scenario.scenario_id, scenario.revision, req), null);
    if (s) {
      const had = scenario.orders.length;
      notify(`${s.hubs.length} hubs ${req.mode === 'random' ? 'generated' : 'imported'}${had ? `. New hubs start a new wave: ${had} orders cleared` : ''}`);
      mapApi.current?.fit();
    }
  });

  const newScenario = (req: HubRequest) => run(async () => {
    changeTool(req.mode === 'empty' ? 'add' : 'select');
    const s = await show(() => api.create(req, req.mode === 'empty' ? 'Untitled scenario' : undefined), null);
    if (s) notify(req.mode === 'empty' ? 'Blank scenario ready. Click a street to place a hub.' : 'New scenario created');
  });

  const edit = (hub: Hub, cap: number, booked: number, name: string) => run(async () => {
    if (!scenario) return;
    const s = await show(() => api.editHub(scenario.scenario_id, hub.id, scenario.revision, cap, booked, name), hub.id);
    if (s) notify(`${name} saved`);
  });

  const remove = (hub: Hub) => run(async () => {
    if (!scenario) return;
    const from = scenario.revision;
    const sid = scenario.scenario_id;
    const s = await show(() => api.removeHub(sid, hub.id, from), null);
    const dropped = s?.dropped_orders?.length ?? 0;
    if (s) notify(`${hub.name} removed${dropped ? ` with ${dropped} order${dropped > 1 ? 's' : ''} no other hub can reach` : ''}`, 'info', {
      label: 'Undo',
      run: () => run(async () => { await show(() => api.restore(sid, s.revision, from), hub.id); setToast(null); }),
    });
  });

  const renameScenario = (id: string, name: string) => run(async () => {
    await api.renameScenario(id, name);
    await refreshLists();
    notify(`Renamed to “${name}”`);
  });

  const deleteScenario = (id: string) => run(async () => {
    const name = recent.find((r) => r.id === id)?.title ?? 'Scenario';
    await api.deleteScenario(id);
    const list = await refreshLists();
    if (id === scenario?.scenario_id) {
      setPending(null);
      setTool('select');
      if (list.length) await show(() => api.scenario(list[0].id), null);
      else await show(() => api.create({ mode: 'empty' }, 'Untitled scenario'), null);
    }
    notify(`Deleted “${name}”`);
  });

  const hubSetKey = scenario ? `${scenario.scenario_id}:${scenario.hubs.map((h) => h.node_id).join(',')}` : '';
  const kinds = useMemo(() => [...new Set((scenario?.hubs ?? []).map((h) => h.source))], [scenario]);
  const stats = useMemo(() => {
    const hubs = scenario?.hubs ?? [];
    const cap = hubs.reduce((s, h) => s + h.capacity_units, 0);
    const free = hubs.reduce((s, h) => s + h.free_units, 0);
    const delay = hubs.length ? Math.round(hubs.reduce((s, h) => s + h.dispatch_delay_s, 0) / hubs.length) : 0;
    const orders = scenario?.orders ?? [];
    const units = orders.reduce((s, o) => s + o.units, 0);
    return { n: hubs.length, cap, free, delay, orders: orders.length, units };
  }, [scenario]);

  if (fatal) {
    return (
      <div className="fatal">
        <div className="fatal__card">
          <Icon name="alert" size={26} />
          <h1>Can't reach the planning service</h1>
          <p>{fatal}</p>
          <code>cd backend; .venv\Scripts\python -m uvicorn app.main:create_app --factory --port 8000</code>
          <button className="btn btn--primary" onClick={() => location.reload()}>Try again</button>
        </div>
      </div>
    );
  }

  return (
    <div className="app">
      <div className="stage">
        <MapView ref={mapApi} basemap={basemap} context={context} hubs={scenario?.hubs ?? []} hubSetKey={hubSetKey}
          orders={scenario?.orders ?? []} selectedOrder={selectedOrder} onSelectOrder={pickOrder}
          selected={selected} catchment={showCatchment ? catchment : null} tileMode={tileMode} insets={insets}
          tool={tool} pending={pending} onSelect={pickHub} onPlace={place} onTileStatus={setTileOk} />
        {!basemap && <div className="map-loading"><span className="spinner" /> Loading Bengaluru streets…</div>}

        <div className="kpis" aria-label="Scenario summary">
          <div className="kpi">
            <span className="kpi__icon kpi__icon--indigo"><Icon name="grid" size={16} /></span>
            <span className="kpi__body"><em>Hubs</em><b>{stats.n}<small>/{MAX_HUBS}</small></b></span>
          </div>
          <div className="kpi">
            <span className="kpi__icon kpi__icon--amber"><Icon name="box" size={16} /></span>
            <span className="kpi__body"><em>Free capacity</em><b>{stats.free}<small>/{stats.cap} units</small></b></span>
          </div>
          <div className="kpi">
            <span className="kpi__icon kpi__icon--sky"><Icon name="clock" size={16} /></span>
            <span className="kpi__body"><em>Avg. dispatch</em><b>{stats.n ? stats.delay : '—'}<small>{stats.n ? 's' : ''}</small></b></span>
          </div>
          <div className="kpi">
            <span className="kpi__icon kpi__icon--orange"><Icon name="package" size={16} /></span>
            <span className="kpi__body"><em>Orders</em><b>{stats.orders}<small>{stats.orders ? ` · ${stats.units} units` : ''}</small></b></span>
          </div>
          <div className="kpi kpi--wide">
            <span className="kpi__icon kpi__icon--emerald"><Icon name="route" size={16} /></span>
            <span className="kpi__body">
              <em>Road network within 5 km</em>
              <b>{coverage ? Math.round(coverage.share * 100) : '—'}<small>{coverage ? '%' : ''}</small></b>
            </span>
            <span className="kpi__bar" aria-hidden="true"><i style={{ width: `${(coverage?.share ?? 0) * 100}%` }} /></span>
          </div>
        </div>

        <div className="float float--tc">
          {readOnly && scenario ? (
            <div className="banner" role="status">
              <Icon name="history" size={15} /> Viewing revision {scenario.revision}
              <button onClick={() => run(async () => { await show(() => api.restore(scenario.scenario_id, scenario.latest_revision, scenario.revision)); notify(`Revision ${scenario.revision} restored`); })}>Restore</button>
              <button className="banner__ghost" onClick={() => show(() => api.scenario(scenario.scenario_id))}>Back to latest</button>
            </div>
          ) : tool === 'add' && !pending ? (
            <div className="hint-pill" role="status"><span className="hint-pill__dot" /> Click a street inside the boundary to place a hub <kbd>Esc</kbd></div>
          ) : tool === 'order' && !pending ? (
            <div className="hint-pill hint-pill--order" role="status"><span className="hint-pill__dot" /> Click a street within 5 km of a hub to place an order <kbd>Esc</kbd></div>
          ) : null}
          {tileMode === 'osm' && !tileOk && <div className="note"><Icon name="wifi" size={14} /> No connection. Showing built-in streets.</div>}
        </div>

        <div className="legend" aria-label="Legend">
          {kinds.map((k) => <span key={k} className="legend__item"><span className={`badge badge--${k} badge--sm`}><i /></span>{KIND_LABEL[k]}</span>)}
          {stats.orders > 0 && <span className="legend__item"><i className="legend__order" />Order</span>}
          {orderSel && <span className="legend__item"><i className="legend__link" />Generating hub<i className="legend__link legend__link--alt" />Other hubs in reach</span>}
          <span className="legend__item"><i className="legend__line" />Study area</span>
          {selectedHub && showCatchment && catchment && (
            <span className="legend__item legend__ramp">{BAND_COLORS.map((c) => <i key={c} style={{ background: c }} />)}<em>0–5 km</em></span>
          )}
        </div>

        <div className="dock" role="toolbar" aria-label="Map tools">
          <div className="dock__group">
            <button className={tool === 'select' ? 'is-on' : ''} aria-pressed={tool === 'select'} onClick={() => changeTool('select')} title="Select (Esc)">
              <Icon name="cursor" size={16} /><span>Select</span>
            </button>
            <button className={`dock__place${tool === 'add' ? ' is-on' : ''}`} aria-pressed={tool === 'add'} disabled={readOnly || stats.n >= MAX_HUBS}
              onClick={() => changeTool(tool === 'add' ? 'select' : 'add')} title="Place a hub (A)">
              <Icon name="target" size={16} /><span>Place hub</span>
            </button>
            <button className={`dock__order${tool === 'order' ? ' is-on' : ''}`} aria-pressed={tool === 'order'} disabled={readOnly || stats.n === 0}
              onClick={() => changeTool(tool === 'order' ? 'select' : 'order')} title={stats.n ? 'Place an order (O)' : 'Add a hub first'}>
              <Icon name="package" size={16} /><span>Place order</span>
            </button>
          </div>
          <span className="dock__sep" />
          <div className="dock__group">
            <button className={tileMode === 'offline' ? 'is-soft' : ''} aria-pressed={tileMode === 'offline'} onClick={() => setTileMode('offline')} title="Built-in streets (works offline)"><span>Streets</span></button>
            <button className={tileMode === 'osm' ? 'is-soft' : ''} aria-pressed={tileMode === 'osm'} onClick={() => setTileMode('osm')} title="OpenStreetMap tiles (needs internet)"><span>OSM</span></button>
          </div>
          <span className="dock__sep" />
          <div className="dock__group">
            <button className="dock__icon" onClick={() => mapApi.current?.zoomOut()} aria-label="Zoom out" title="Zoom out"><Icon name="minus" size={16} /></button>
            <button className="dock__icon" onClick={() => mapApi.current?.zoomIn()} aria-label="Zoom in" title="Zoom in"><Icon name="plus" size={16} /></button>
            <button className="dock__icon" onClick={() => mapApi.current?.fit()} aria-label="Fit hubs" title="Fit hubs"><Icon name="fit" size={16} /></button>
            <button className="dock__icon" onClick={() => setAboutOpen(true)} aria-label="Map data" title="Map data"><Icon name="info" size={16} /></button>
          </div>
        </div>
      </div>

      <Sidebar key={scenario?.scenario_id ?? 'none'} scenario={scenario} title={title} readOnly={readOnly} busy={busy} tool={tool}
        sources={sources} revisions={revisions} recent={recent} onTool={changeTool}
        onOrders={orderOp} onClearOrders={clearOrders}
        onReplace={replace} onNewScenario={newScenario} onError={(m) => notify(m, 'error')}
        onRenameScenario={renameScenario} onDeleteScenario={deleteScenario}
        onOpenRevision={(r) => { if (!scenario) return; setPending(null); show(() => api.scenario(scenario.scenario_id, r)).catch((e) => notify(e.message, 'error')); }}
        onOpenScenario={(id) => { setPending(null); setTool('select'); show(() => api.scenario(id), null).then(() => mapApi.current?.fit()).catch((e) => notify(e.message, 'error')); }} />

      <DetailPanel hubs={scenario?.hubs ?? []} selected={selectedHub} pending={pending} coverage={coverage} catchment={catchment}
        catchmentLoading={catchLoading} showCatchment={showCatchment} readOnly={readOnly} busy={busy}
        orders={scenario?.orders ?? []} selectedOrder={orderSel} tab={rightTab} onTab={setRightTab}
        onSelectOrder={pickOrder} onRemoveOrder={removeOrder}
        onConfirmOrder={(units, handover) => pending && orderOp({ operation: 'manual', lat: pending.click[0], lon: pending.click[1], units, handover_s: handover })}
        onSelect={pickHub} onToggleCatchment={setShowCatchment} onEdit={edit} onRemove={remove}
        onConfirmPlace={confirmPlace} onCancelPlace={() => setPending(null)} onStartPlacing={() => changeTool('add')} />

      {toast && (
        <div className={`toast toast--${toast.tone}`} role="status">
          <span className="toast__icon"><Icon name={toast.tone === 'error' ? 'alert' : 'check'} size={14} /></span>
          <span>{toast.msg}</span>
          {toast.action && <button onClick={toast.action.run}>{toast.action.label}</button>}
        </div>
      )}

      {aboutOpen && health && (
        <div className="modal" role="dialog" aria-modal="true" aria-labelledby="about-title" onClick={() => setAboutOpen(false)}>
          <div className="modal__card" onClick={(e) => e.stopPropagation()}>
            <div className="panel-head panel-head--row">
              <h2 id="about-title">Map data</h2>
              <button className="icon-btn" onClick={() => setAboutOpen(false)} aria-label="Close"><Icon name="close" size={16} /></button>
            </div>
            <p className="muted">Streets come from OpenStreetMap and ship with the app, so the map works offline. Hub locations, capacities and workloads are generated or entered for planning exercises.</p>
            <dl>
              <div className="kv"><dt>Source</dt><dd><a href={health.license_url} target="_blank" rel="noopener noreferrer">{health.attribution}</a> · {health.license}</dd></div>
              <div className="kv"><dt>Snapshot</dt><dd>{health.osm_snapshot?.slice(0, 10)}</dd></div>
              <div className="kv"><dt>Study area</dt><dd>Central Bengaluru, 12.925–13.014 N, 77.555–77.652 E</dd></div>
              <div className="kv"><dt>Road network</dt><dd>{health.counts.nodes.toLocaleString()} intersections · {health.counts.directed_edges.toLocaleString()} directed links</dd></div>
              <div className="kv"><dt>Graph version</dt><dd className="mono">{health.versions.graph_sha256.slice(0, 12)}</dd></div>
            </dl>
          </div>
        </div>
      )}
    </div>
  );
}
