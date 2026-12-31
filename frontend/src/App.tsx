import Reliability from './Reliability';
import SocialAuth from './SocialAuth';
import { useCallback, useEffect, useMemo, useState } from 'react';
import type { FormEvent } from 'react';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock3,
  Cpu,
  HardDrive,
  Loader2,
  LogOut,
  Mail,
  MemoryStick,
  Network,
  Play,
  Plus,
  RefreshCw,
  Server,
  ShieldCheck,
  Timer,
  Trash2,
  TrendingUp,
  XCircle,
  Zap,
} from 'lucide-react';
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';

// Browser traffic stays on this origin and is proxied to the API, so the
// session cookie is first-party and SameSite=Lax protects it.
const API = '';
const CSRF_COOKIE = 'cloudpulse_csrf';
const UNSAFE = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);

type User = { id: number; email: string; display_name: string; role: string };
type TokenResponse = { access_token: string; token_type: string; user: User };
type MonitorStatus = 'up' | 'down' | 'unknown';
type Monitor = {
  id: number;
  name: string;
  url: string;
  method: string;
  expected_status: number;
  interval_seconds: number;
  timeout_seconds: number;
  active: boolean;
  status: MonitorStatus;
  uptime_ratio: number | null;
  checks: number;
  successes: number;
  avg_latency_ms: number | null;
  p50_latency_ms: number | null;
  p95_latency_ms: number | null;
  last_checked_at: string | null;
  last_status_code: number | null;
  last_response_ms: number | null;
  last_error: string | null;
  consecutive_failures: number;
  open_incident: Incident | null;
  created_at: string;
};
type Check = {
  id: number;
  ok: boolean;
  status_code: number | null;
  response_ms: number | null;
  error: string | null;
  redirect_count: number;
  final_url: string | null;
  triggered_by: string;
  checked_at: string;
};
type Incident = {
  id: number;
  monitor_id: number;
  monitor: string | null;
  status: string;
  cause: string;
  failure_count: number;
  started_at: string;
  resolved_at: string | null;
};
type Anomaly = {
  id: number;
  monitor_id: number;
  monitor: string | null;
  value: number;
  baseline: number;
  zscore: number;
  reason: string;
  created_at: string;
};
type Stats = {
  monitors: number;
  active_monitors: number;
  up: number;
  down: number;
  unknown: number;
  checks_24h: number;
  uptime_ratio: number | null;
  avg_latency_ms: number | null;
  p95_latency_ms: number | null;
  open_incidents: number;
  anomalies_24h: number;
};
type HostMetrics = {
  timestamp: string;
  cpu: number;
  memory: number;
  disk: number;
  network_sent: number;
  network_recv: number;
  uptime_seconds: number;
};
type SystemState = { enabled: boolean; available?: boolean; metrics: HostMetrics | null; samples?: HostMetrics[] };

class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

function csrfToken(): string | null {
  if (typeof document === 'undefined') return null;
  const entry = document.cookie.split('; ').find((row) => row.startsWith(`${CSRF_COOKIE}=`));
  return entry ? decodeURIComponent(entry.slice(CSRF_COOKIE.length + 1)) : null;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body) headers.set('Content-Type', 'application/json');
  if (UNSAFE.has((init.method || 'GET').toUpperCase())) {
    const csrf = csrfToken();
    if (csrf) headers.set('X-CSRF-Token', csrf);
  }
  const response = await fetch(`${API}${path}`, { ...init, headers, credentials: 'include', cache: 'no-store' });
  const text = await response.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }
  if (!response.ok) {
    const payload = data as { detail?: unknown } | null;
    let detail = payload && typeof payload === 'object' ? payload.detail : null;
    if (Array.isArray(detail)) detail = detail.map((item: { msg?: string }) => item.msg).join(', ');
    throw new ApiError(typeof detail === 'string' ? detail : `Request failed (HTTP ${response.status})`, response.status);
  }
  return data as T;
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'Something went wrong.';
}

function formatPercent(value: number | null | undefined): string {
  return value == null ? '—' : `${value.toFixed(1)}%`;
}

function formatMs(value: number | null | undefined): string {
  return value == null ? '—' : `${value.toFixed(0)} ms`;
}

function formatTime(value: string | null | undefined): string {
  return value ? new Date(value).toLocaleString() : 'Never';
}

function formatUptime(seconds: number): string {
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  return `${days}d ${hours}h ${minutes}m`;
}

const emptyStats: Stats = {
  monitors: 0,
  active_monitors: 0,
  up: 0,
  down: 0,
  unknown: 0,
  checks_24h: 0,
  uptime_ratio: null,
  avg_latency_ms: null,
  p95_latency_ms: null,
  open_incidents: 0,
  anomalies_24h: 0,
};

const stages = [
  {name:'Healthy', start:0, end:10, detail:'10 checks passed before the first failure.'},
  {name:'Incident', start:10, end:14, detail:'Four failed checks grouped into one incident.'},
  {name:'Recovery', start:14, end:24, detail:'Service recovered and the next ten checks passed.'},
]

function AuthView({ onAuthenticated }: { onAuthenticated: (user: User) => void }) {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const [stage, setStage] = useState(stages[1])
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      const result =
        mode === 'login'
          ? await request<TokenResponse>('/api/auth/login/json', {
              method: 'POST',
              body: JSON.stringify({ email, password }),
            })
          : await request<TokenResponse>('/api/auth/register', {
              method: 'POST',
              body: JSON.stringify({ email, display_name: displayName, password }),
            });
      onAuthenticated(result.user);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-shell">
      <section className="auth-hero">
        <div className="brand">
          <div className="brandmark" aria-hidden="true">
            <Activity size={20} />
          </div>
          <div className="brandtext">
            <b>CloudPulse</b>
            <span>Synthetic monitoring</span>
          </div>
        </div>
        <div className="auth-copy">
          <p className="label">Uptime, latency, incidents</p>
          <h1>Know before your users do.</h1>
          <p className="auth-lead">
            Track uptime and latency. See when a service failed and when it recovered.
          </p>
          <figure className="trace">
            <figcaption>Sample checks <span>24 hourly checks</span></figcaption>
            <div className="trace-bars" aria-hidden="true">
              {[32,35,29,29,33,40,42,38,30,52,82,98,96,82,54,43,35,32,30,34,36,31,35,32].map((h,i)=>
                <i key={i} data-active={i>=stage.start && i<stage.end} style={{height:h+'%'}} className={i>=10 && i<=13?'outage':''}/>)}
            </div>
            <div role="group" aria-label="Sample timeline">
              {stages.map(item=><button type="button" key={item.name} aria-pressed={stage===item}
                onClick={()=>setStage(item)}>{item.name}</button>)}
            </div>
            <p aria-live="polite">{stage.detail}</p>
          </figure>
          <ul className="feature-list">
            <li>
              <ShieldCheck size={17} />
              <span>SSRF-safe checks with per-hop private-network blocking</span>
            </li>
            <li>
              <TrendingUp size={17} />
              <span>Uptime, p50/p95 latency and 24-hour reliability summaries</span>
            </li>
            <li>
              <Zap size={17} />
              <span>Prometheus metrics and a scheduled check endpoint</span>
            </li>
          </ul>
        </div>
        <div className="auth-meta">
          <span>HTTP monitoring</span>
          <span>FastAPI · PostgreSQL · React · Prometheus</span>
        </div>
      </section>

      <section className="auth-panel">
        <div className="auth-card">
          <div className="auth-tabs" role="tablist" aria-label="Account">
            <button
              role="tab"
              aria-selected={mode === 'login'}
              className={mode === 'login' ? 'active' : ''}
              onClick={() => setMode('login')}
              type="button"
            >
              Sign in
            </button>
            <button
              role="tab"
              aria-selected={mode === 'register'}
              className={mode === 'register' ? 'active' : ''}
              onClick={() => setMode('register')}
              type="button"
            >
              Create account
            </button>
          </div>
          <h2>{mode === 'login' ? 'Sign in to your board' : 'Open a workspace'}</h2>
          <p className="auth-sub">
            {mode === 'login'
              ? 'See monitors, incidents and latency trends.'
              : 'Social sign-up creates an analyst account.'}
          </p>
          {error && (
            <div className="error">
              <AlertTriangle size={17} /> <span>{error}</span>
            </div>
          )}
          <SocialAuth/>
          <form onSubmit={submit}>
            {mode === 'register' && (
              <label className="field">
                <span>Display name</span>
                <input
                  value={displayName}
                  onChange={(event) => setDisplayName(event.target.value)}
                  placeholder="Alex Analyst"
                  autoComplete="name"
                  minLength={1}
                  required
                />
              </label>
            )}
            <label className="field">
              <span>Email</span>
              <input
                type="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="analyst@example.com"
                autoComplete="email"
                required
              />
            </label>
            <label className="field">
              <span>Password</span>
              <input
                type="password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                placeholder="At least 8 characters"
                autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                minLength={8}
                required
              />
            </label>
            <button className="btn primary wide" disabled={busy}>
              {busy ? (
                <>
                  <Loader2 size={16} className="spin" /> Please wait…
                </>
              ) : mode === 'login' ? (
                <>
                  <Mail size={16} /> Sign in
                </>
              ) : (
                <>
                  <Plus size={16} /> Create account
                </>
              )}
            </button>
          </form>
          <p className="auth-note">
            Demo deployments may disable registration after the first administrator is created.
          </p>
        </div>
      </section>
    </main>
  );
}

function StatusPill({ status }: { status: MonitorStatus }) {
  const label = status === 'unknown' ? 'Pending' : status === 'up' ? 'Up' : 'Down';
  return (
    <span className={`status ${status}`}>
      <i aria-hidden="true" /> {label}
    </span>
  );
}

function StatCard({
  label,
  value,
  sub,
  icon: Icon,
  tone,
}: {
  label: string;
  value: string;
  sub: string;
  icon: typeof Activity;
  tone: 'good' | 'bad' | 'warn' | 'neutral';
}) {
  return (
    <div className={`board-cell ${tone}`}>
      <span className="cell-label">
        <i className={`square ${tone}`} aria-hidden="true" />
        {label}
        <Icon size={14} className="cell-icon" aria-hidden="true" />
      </span>
      <b className="cell-value num">{value}</b>
      <span className="cell-sub">{sub}</span>
    </div>
  );
}

function HostCard({ label, value, sub, icon: Icon }: { label: string; value: string; sub: string; icon: typeof Cpu }) {
  return (
    <div className="board-cell host-cell">
      <span className="cell-label">
        {label}
        <Icon size={14} className="cell-icon" aria-hidden="true" />
      </span>
      <b className="cell-value num">{value}</b>
      <span className="cell-sub">{sub}</span>
    </div>
  );
}

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [booting, setBooting] = useState(true);

  const [monitors, setMonitors] = useState<Monitor[]>([]);
  const [stats, setStats] = useState<Stats>(emptyStats);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [anomalies, setAnomalies] = useState<Anomaly[]>([]);
  const [system, setSystem] = useState<SystemState | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [checks, setChecks] = useState<Check[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busyId, setBusyId] = useState<number | null>(null);
  const [busyAll, setBusyAll] = useState(false);
  const [showForm, setShowForm] = useState(false);
  const [creating, setCreating] = useState(false);
  const [formError, setFormError] = useState('');
  const [newName, setNewName] = useState('');
  const [newUrl, setNewUrl] = useState('');
  const [newMethod, setNewMethod] = useState<'GET' | 'HEAD'>('GET');
  const [newExpected, setNewExpected] = useState('200');
  const [newTimeout, setNewTimeout] = useState('10');

  const logout = useCallback(async () => {
    try {
      await request('/api/auth/logout', { method: 'POST' });
    } catch {
      // Ignore network errors; local state is cleared regardless.
    }
    setUser(null);
    setMonitors([]);
    setStats(emptyStats);
    setIncidents([]);
    setAnomalies([]);
    setChecks([]);
    setSystem(null);
  }, []);

  const handleFailure = useCallback(
    (err: unknown) => {
      if (err instanceof ApiError && err.status === 401) {
        void logout();
        return;
      }
      setError(errorMessage(err));
    },
    [logout],
  );

  const loadChecks = useCallback(
    async (monitorId: number) => {
      if (!user) return;
      try {
        const data = await request<Check[]>(`/api/monitors/${monitorId}/checks?limit=60`);
        setChecks(data);
      } catch (err) {
        handleFailure(err);
      }
    },
    [user, handleFailure],
  );

  const loadAll = useCallback(
    async (silent = false) => {
      if (!user) return;
      if (!silent) setLoading(true);
      try {
        const [monitorData, statData, incidentData, anomalyData] = await Promise.all([
          request<Monitor[]>('/api/monitors'),
          request<Stats>('/api/stats'),
          request<Incident[]>('/api/incidents?limit=20'),
          request<Anomaly[]>('/api/anomalies?limit=20'),
        ]);
        setMonitors(monitorData);
        setStats(statData);
        setIncidents(incidentData);
        setAnomalies(anomalyData);
        setSelectedId((current) => (current && monitorData.some((item) => item.id === current) ? current : monitorData[0]?.id ?? null));
        setError('');

        const systemState = await request<SystemState>('/api/system/current').catch(() => null);
        if (systemState) {
          let samples: HostMetrics[] = [];
          if (systemState.enabled && systemState.available) {
            const history = await request<{ enabled: boolean; samples: HostMetrics[] }>(
              '/api/system/history?minutes=60',
            ).catch(() => null);
            if (history) samples = history.samples;
          }
          setSystem({ ...systemState, samples });
        }
      } catch (err) {
        handleFailure(err);
      } finally {
        setLoading(false);
      }
    },
    [user, handleFailure],
  );

  useEffect(() => {
    request<User>('/api/auth/me')
      .then(setUser)
      .catch(() => {})
      .finally(() => setBooting(false));
  }, []);

  useEffect(() => {
    if (user) loadAll();
  }, [user, loadAll]);

  useEffect(() => {
    if (user && selectedId) loadChecks(selectedId);
  }, [user, selectedId, loadChecks]);

  useEffect(() => {
    if (!user) return;
    const interval = window.setInterval(() => {
      loadAll(true);
      if (selectedId) loadChecks(selectedId);
    }, 30000);
    return () => window.clearInterval(interval);
  }, [user, selectedId, loadAll, loadChecks]);

  function onAuthenticated(account: User) {
    setUser(account);
  }

  async function createMonitor(event: FormEvent) {
    event.preventDefault();
    if (!user) return;
    setCreating(true);
    setFormError('');
    try {
      const created = await request<Monitor>('/api/monitors', {
        method: 'POST',
        body: JSON.stringify({
          name: newName.trim(),
          url: newUrl.trim(),
          method: newMethod,
          expected_status: Number(newExpected),
          timeout_seconds: Number(newTimeout),
        }),
      });
      setNotice(`Monitor "${created.name}" created.`);
      setShowForm(false);
      setNewName('');
      setNewUrl('');
      setNewMethod('GET');
      setNewExpected('200');
      setNewTimeout('10');
      setSelectedId(created.id);
      await loadAll(true);
      await loadChecks(created.id);
    } catch (err) {
      setFormError(errorMessage(err));
    } finally {
      setCreating(false);
    }
  }

  async function checkOne(monitorId: number) {
    if (!user) return;
    setBusyId(monitorId);
    setNotice('');
    try {
      const result = await request<{ monitor: Monitor; anomaly: Anomaly | null }>(
        `/api/monitors/${monitorId}/check`,
        { method: 'POST' },
      );
      setNotice(
        `${result.monitor.name}: ${result.monitor.status.toUpperCase()} · ${formatMs(result.monitor.last_response_ms)}${
          result.anomaly ? ' · latency anomaly recorded' : ''
        }`,
      );
      await loadAll(true);
      await loadChecks(monitorId);
    } catch (err) {
      handleFailure(err);
    } finally {
      setBusyId(null);
    }
  }

  async function checkAll() {
    if (!user) return;
    setBusyAll(true);
    setNotice('');
    try {
      const result = await request<{ checked: number; up: number; down: number }>('/api/monitors/check-all', {
        method: 'POST',
      });
      setNotice(`Ran ${result.checked} checks · ${result.up} up · ${result.down} down.`);
      await loadAll(true);
      if (selectedId) await loadChecks(selectedId);
    } catch (err) {
      handleFailure(err);
    } finally {
      setBusyAll(false);
    }
  }

  async function toggleActive(monitor: Monitor) {
    if (!user) return;
    try {
      await request<Monitor>(`/api/monitors/${monitor.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ active: !monitor.active }),
      });
      await loadAll(true);
    } catch (err) {
      handleFailure(err);
    }
  }

  async function removeMonitor(monitor: Monitor) {
    if (!user) return;
    if (!window.confirm(`Delete "${monitor.name}" and its check history?`)) return;
    try {
      await request<void>(`/api/monitors/${monitor.id}`, { method: 'DELETE' });
      if (selectedId === monitor.id) setSelectedId(null);
      setNotice(`Monitor "${monitor.name}" deleted.`);
      await loadAll(true);
    } catch (err) {
      handleFailure(err);
    }
  }

  const selected = useMemo(
    () => monitors.find((monitor) => monitor.id === selectedId) ?? monitors[0] ?? null,
    [monitors, selectedId],
  );

  const chartData = useMemo(
    () =>
      checks.map((check) => ({
        time: new Date(check.checked_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }),
        latency: check.response_ms ?? 0,
        ok: check.ok ? 1 : 0,
      })),
    [checks],
  );

  if (booting) {
    return (
      <main style={{ display: 'grid', placeItems: 'center', minHeight: '100vh' }}>
        <span className="muted" style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
          <Loader2 size={16} className="spin" /> Restoring session…
        </span>
      </main>
    );
  }

  if (!user) {
    return <AuthView onAuthenticated={onAuthenticated} />;
  }

  return (
    <main className="shell">
      <header className="topbar">
        <div className="brand">
          <div className="brandmark" aria-hidden="true">
            <Activity size={20} />
          </div>
          <div className="brandtext">
            <b>CloudPulse</b>
            <span>Synthetic monitoring</span>
          </div>
        </div>
        <div className="top-actions">
          <span className="live">
            <i /> Live
          </span>
          <span className="user-chip">
            <span className="avatar">{user.display_name.slice(0, 1).toUpperCase()}</span>
            <span className="user-name">
              {user.display_name}
              <small>{user.role}</small>
            </span>
          </span>
          <button className="btn ghost small" onClick={logout} type="button">
            <LogOut size={14} /> Sign out
          </button>
        </div>
      </header>
      <SocialAuth account/>

      <section className="intro">
        <div>
          <p className="label">Overview</p>
          <h1>Service reliability</h1>
          <p>Monitor endpoints, group failures into incidents and explain latency anomalies.</p>
        </div>
        <div className="intro-actions">
          <button className="btn primary" onClick={() => setShowForm((value) => !value)} type="button">
            <Plus size={15} /> Add monitor
          </button>
          <button className="btn ghost" onClick={checkAll} disabled={busyAll || monitors.length === 0} type="button">
            {busyAll ? <Loader2 size={15} className="spin" /> : <Zap size={15} />} Check all
          </button>
          <button className="btn ghost" onClick={() => loadAll()} disabled={loading} type="button">
            {loading ? <Loader2 size={15} className="spin" /> : <RefreshCw size={15} />} Refresh
          </button>
        </div>
      </section>

      <Reliability monitors={monitors} incidents={incidents} request={request}/>

      {error && (
        <div className="error" role="alert">
          <AlertTriangle size={17} /> <span>{error}</span>
          <button className="link" onClick={() => setError('')} type="button">
            Dismiss
          </button>
        </div>
      )}
      {notice && (
        <div className="notice" role="status">
          <CheckCircle2 size={17} /> <span>{notice}</span>
          <button className="link" onClick={() => setNotice('')} type="button">
            Dismiss
          </button>
        </div>
      )}

      <section className="board stats-board" aria-label="Workspace summary">
        <StatCard
          label="Monitors"
          value={String(stats.monitors)}
          sub={`${stats.active_monitors} active`}
          icon={Server}
          tone="neutral"
        />
        <StatCard label="Operational" value={String(stats.up)} sub="Last check succeeded" icon={CheckCircle2} tone="good" />
        <StatCard label="Failing" value={String(stats.down)} sub="Last check failed" icon={XCircle} tone="bad" />
        <StatCard
          label="Open incidents"
          value={String(stats.open_incidents)}
          sub={`${stats.anomalies_24h} anomalies in 24h`}
          icon={AlertTriangle}
          tone={stats.open_incidents ? 'warn' : 'neutral'}
        />
        <StatCard
          label="24h uptime"
          value={formatPercent(stats.uptime_ratio)}
          sub={`${stats.checks_24h} checks recorded`}
          icon={ShieldCheck}
          tone={stats.uptime_ratio != null && stats.uptime_ratio < 99 ? 'warn' : 'good'}
        />
        <StatCard label="Avg latency" value={formatMs(stats.avg_latency_ms)} sub={`p95 ${formatMs(stats.p95_latency_ms)}`} icon={Timer} tone="neutral" />
      </section>

      {showForm && (
        <section className="panel add-form">
          <div className="panel-head">
            <div>
              <h2>Add a monitor</h2>
              <p>Private, loopback and metadata addresses are rejected before any request is made.</p>
            </div>
            <Plus size={16} aria-hidden="true" />
          </div>
          {formError && (
            <div className="error inline" role="alert">
              <AlertTriangle size={16} /> <span>{formError}</span>
            </div>
          )}
          <form onSubmit={createMonitor}>
            <div className="form-grid">
              <label className="field">
                <span>Name</span>
                <input value={newName} onChange={(event) => setNewName(event.target.value)} placeholder="Public API" required />
              </label>
              <label className="field wide-field">
                <span>URL</span>
                <input
                  value={newUrl}
                  onChange={(event) => setNewUrl(event.target.value)}
                  placeholder="https://api.example.com/health"
                  required
                />
              </label>
              <label className="field">
                <span>Method</span>
                <select value={newMethod} onChange={(event) => setNewMethod(event.target.value as 'GET' | 'HEAD')}>
                  <option value="GET">GET</option>
                  <option value="HEAD">HEAD</option>
                </select>
              </label>
              <label className="field">
                <span>Expected status</span>
                <input
                  type="number"
                  min={0}
                  max={599}
                  value={newExpected}
                  onChange={(event) => setNewExpected(event.target.value)}
                />
              </label>
              <label className="field">
                <span>Timeout (s)</span>
                <input
                  type="number"
                  min={1}
                  max={60}
                  value={newTimeout}
                  onChange={(event) => setNewTimeout(event.target.value)}
                />
              </label>
            </div>
            <div className="form-actions">
              <button className="btn primary" disabled={creating} type="submit">
                {creating ? <Loader2 size={15} className="spin" /> : <Plus size={15} />} Create monitor
              </button>
              <button className="btn ghost" onClick={() => setShowForm(false)} type="button">
                Cancel
              </button>
            </div>
          </form>
        </section>
      )}

      <div className="section-head">
        <h2>Monitors</h2>
        <span>{loading ? 'Refreshing…' : `Auto-refresh 30s · ${monitors.length} configured`}</span>
      </div>

      {monitors.length === 0 ? (
        <div className="panel empty-state">
          <span className="empty-mark" aria-hidden="true">
            <Server size={22} />
          </span>
          <h3>No monitors yet</h3>
          <p>Add an HTTP endpoint to start collecting uptime and latency data.</p>
          <button className="btn primary" onClick={() => setShowForm(true)} type="button">
            <Plus size={15} /> Add your first monitor
          </button>
        </div>
      ) : (
        <section className="monitor-board" aria-label="Monitors">
          <div className="board-head" aria-hidden="true">
            <span>Monitor</span>
            <span>Uptime 24h</span>
            <span>p95 latency</span>
            <span>Last code</span>
            <span>Checks</span>
            <span>Status</span>
            <span>Actions</span>
          </div>
          {monitors.map((monitor) => (
            <article
              key={monitor.id}
              className={`monitor-row ${selected?.id === monitor.id ? 'selected' : ''}`}
              onClick={() => setSelectedId(monitor.id)}
            >
              <div className="monitor-id">
                <b>{monitor.name}</b>
                <span className="monitor-url">{monitor.url}</span>
              </div>
              <div className="m-cell">
                <small>Uptime 24h</small>
                <b className="num">{formatPercent(monitor.uptime_ratio)}</b>
              </div>
              <div className="m-cell">
                <small>p95 latency</small>
                <b className="num">{formatMs(monitor.p95_latency_ms)}</b>
              </div>
              <div className="m-cell">
                <small>Last code</small>
                <b className="num">{monitor.last_status_code ?? '—'}</b>
              </div>
              <div className="m-cell">
                <small>Checks</small>
                <b className="num">{monitor.checks}</b>
              </div>
              <div className="m-state">
                <StatusPill status={monitor.status} />
                <small>
                  {monitor.last_checked_at ? formatTime(monitor.last_checked_at) : 'Not checked yet'}
                  {!monitor.active ? ' · paused' : ''}
                </small>
              </div>
              <div className="m-actions" onClick={(event) => event.stopPropagation()}>
                <button
                  className="btn ghost small"
                  onClick={() => checkOne(monitor.id)}
                  disabled={busyId === monitor.id || !monitor.active}
                  aria-label={`Check ${monitor.name}`}
                  type="button"
                >
                  {busyId === monitor.id ? <Loader2 size={13} className="spin" /> : <Play size={13} />} Check
                </button>
                <button className="btn ghost small" onClick={() => toggleActive(monitor)} type="button">
                  {monitor.active ? 'Pause' : 'Resume'}
                </button>
                <button
                  className="btn danger small"
                  onClick={() => removeMonitor(monitor)}
                  aria-label={`Delete ${monitor.name}`}
                  type="button"
                >
                  <Trash2 size={13} />
                </button>
              </div>
              {monitor.last_error && <div className="inline-error">{monitor.last_error}</div>}
            </article>
          ))}
        </section>
      )}

      <section className="band">
        <div className="detail-grid">
          <div className="chart-card">
            <div className="card-heading">
              <div>
                <h2>{selected ? `${selected.name} latency` : 'Latency timeline'}</h2>
                <p>Response time across the latest {checks.length} checks</p>
              </div>
              <span className="legend">
                <i /> Response ms
              </span>
            </div>
            <div className="chart">
              {chartData.length ? (
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={chartData}>
                    <defs>
                      <linearGradient id="latencyFill" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor="#f4b522" stopOpacity={0.28} />
                        <stop offset="95%" stopColor="#f4b522" stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid stroke="#2f343b" strokeDasharray="2 4" />
                    <XAxis dataKey="time" tick={{ fill: '#a6acb5', fontSize: 10 }} minTickGap={35} />
                    <YAxis tick={{ fill: '#a6acb5', fontSize: 10 }} width={48} />
                    <Tooltip
                      contentStyle={{
                        background: '#0a0d13',
                        border: '2px solid #34383f',
                        borderRadius: 0,
                        color: '#edf0f4',
                        fontFamily: '"Chivo Mono", monospace',
                        fontSize: 11,
                      }}
                      formatter={(value) => [`${Number(value ?? 0).toFixed(0)} ms`, 'Latency'] as [string, string]}
                    />
                    <Area
                      type="monotone"
                      dataKey="latency"
                      name="Latency"
                      stroke="#f4b522"
                      fill="url(#latencyFill)"
                      strokeWidth={2}
                      dot={false}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              ) : (
                <div className="empty">
                  <Timer size={22} /> Run a check to build the latency timeline.
                </div>
              )}
            </div>
          </div>

          <div className="checks-card">
            <div className="card-heading">
              <div>
                <h2>Recent checks</h2>
                <p>{selected ? selected.name : 'Select a monitor'}</p>
              </div>
              <Clock3 size={16} aria-hidden="true" />
            </div>
            {checks.length ? (
              <div className="checks">
                {checks
                  .slice(-12)
                  .reverse()
                  .map((check) => (
                    <div className="check-row" key={check.id}>
                      <span className={`dot ${check.ok ? 'good' : 'bad'}`} />
                      <span className="mono">{new Date(check.checked_at).toLocaleTimeString()}</span>
                      <span className={`code ${check.ok ? 'good' : 'bad'}`}>{check.status_code ?? 'ERR'}</span>
                      <span className="mono ms">{check.response_ms != null ? `${check.response_ms.toFixed(0)} ms` : '—'}</span>
                    </div>
                  ))}
              </div>
            ) : (
              <div className="empty small-empty">
                <Clock3 size={18} /> No checks recorded for this monitor.
              </div>
            )}
          </div>
        </div>
      </section>

      <section className="bottom-grid">
        <div className="panel">
          <div className="card-heading">
            <div>
              <h2>Incidents</h2>
              <p>Consecutive failures grouped into a single incident</p>
            </div>
            <AlertTriangle size={16} aria-hidden="true" />
          </div>
          {incidents.length ? (
            <div className="event-list">
              {incidents.slice(0, 6).map((incident) => (
                <div className="event" key={incident.id}>
                  <span className={`severity ${incident.status === 'open' ? 'critical' : 'resolved'}`} aria-hidden="true" />
                  <div>
                    <b>
                      {incident.monitor ?? 'Monitor'} · {incident.status}
                    </b>
                    <p>{incident.cause}</p>
                    <small>
                      {formatTime(incident.started_at)}
                      {incident.resolved_at ? ` · resolved ${formatTime(incident.resolved_at)}` : ''}
                    </small>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="empty small-empty">
              <ShieldCheck size={18} /> No incidents recorded.
            </div>
          )}
        </div>

        <div className="panel">
          <div className="card-heading">
            <div>
              <h2>Latency anomalies</h2>
              <p>Rolling z-score deviations from the recent baseline</p>
            </div>
            <Activity size={16} aria-hidden="true" />
          </div>
          {anomalies.length ? (
            <div className="event-list">
              {anomalies.slice(0, 6).map((anomaly) => (
                <div className="event" key={anomaly.id}>
                  <span className="severity anomaly" aria-hidden="true" />
                  <div>
                    <b>
                      {anomaly.monitor ?? 'Monitor'} · {anomaly.value.toFixed(0)} ms
                    </b>
                    <p>{anomaly.reason}</p>
                    <small>
                      {formatTime(anomaly.created_at)} · z={anomaly.zscore}
                    </small>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="empty small-empty">
              <Clock3 size={18} /> Baseline needs at least 8 successful checks.
            </div>
          )}
        </div>
      </section>

      {system?.enabled && system.available && system.metrics && (
        <section className="host-section">
          <div className="section-head">
            <h2>Local host agent</h2>
            <span>Optional · serverless deployments disable host counters</span>
          </div>
          <div className="board host-grid">
            <HostCard
              label="CPU"
              value={`${system.metrics.cpu.toFixed(1)}%`}
              sub="Host processor utilization"
              icon={Cpu}
            />
            <HostCard
              label="Memory"
              value={`${system.metrics.memory.toFixed(1)}%`}
              sub="Physical memory utilization"
              icon={MemoryStick}
            />
            <HostCard
              label="Disk"
              value={`${system.metrics.disk.toFixed(1)}%`}
              sub="Root filesystem utilization"
              icon={HardDrive}
            />
            <HostCard
              label="Host uptime"
              value={formatUptime(system.metrics.uptime_seconds)}
              sub={`Network ${system.metrics.network_sent.toFixed(1)} MB sent · ${system.metrics.network_recv.toFixed(1)} MB received`}
              icon={Network}
            />
          </div>
        </section>
      )}

      <footer>
        <span>
          CloudPulse <b>v2.0.0</b> · synthetic monitoring
        </span>
        <span>
          <a href={`${API}/docs`} target="_blank" rel="noreferrer">
            API documentation ↗
          </a>
          {' · '}
          <a href={`${API}/metrics`} target="_blank" rel="noreferrer">
            Prometheus metrics ↗
          </a>
        </span>
      </footer>
    </main>
  );
}
