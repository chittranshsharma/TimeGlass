import { useEffect, useRef, useState, type ChangeEvent, type ReactNode } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import * as Tabs from '@radix-ui/react-tabs';
import { Activity, AlertTriangle, ArrowDownToLine, ArrowRight, BookOpen, Box, Check, CheckCircle2, ChevronRight, CircleDot, Clock3, Code2, FileJson, FlaskConical, FolderOpen, Hourglass, Layers3, LoaderCircle, Play, Plus, RefreshCw, Search, Settings2, ShieldCheck, Sparkles, Square, Upload, Workflow, X } from 'lucide-react';
import { api, formatBytes, pretty } from './api';
import { active, type AIResult, type Capsule, type CapsuleSummary, type Job, type RecordedAction, type Reduction, type ReplayResult, type SystemStatus } from './types';

type Navigation = { capsule: string; event: string; view: string; section: string };
const readNavigation = (): Navigation => {
  const params = new URLSearchParams(window.location.hash.slice(1));
  return { capsule: params.get('capsule') ?? '', event: params.get('event') ?? '', view: params.get('view') ?? 'timeline', section: params.get('section') ?? 'investigations' };
};
const fixtureNames: Record<string, string> = { 'checkout-v1': 'Duplicate webhook', 'timeout-v1': 'Payment timeout retry', 'inventory-v1': 'Inventory oversell' };
const titles: Record<string, string> = { 'checkout-v1': 'One event. Two orders.', 'timeout-v1': 'A retry charged twice.', 'inventory-v1': 'Stock fell below zero.' };
const date = (value: string) => value ? new Date(value).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : 'Time not recorded';

function useNavigation() {
  const [navigation, setNavigation] = useState(readNavigation);
  useEffect(() => { const listener = () => setNavigation(readNavigation()); window.addEventListener('hashchange', listener); return () => window.removeEventListener('hashchange', listener); }, []);
  const navigate = (patch: Partial<Navigation>) => {
    const next = { ...readNavigation(), ...patch };
    const params = new URLSearchParams();
    Object.entries(next).forEach(([key, value]) => { if (value) params.set(key, value); });
    window.location.hash = params.toString();
  };
  return [navigation, navigate] as const;
}

function Tag({ children, tone = 'neutral' }: { children: ReactNode; tone?: string }) { return <span className={`tag ${tone}`}>{children}</span>; }
function ErrorMessage({ error, onDismiss }: { error: unknown; onDismiss?: () => void }) {
  if (!error) return null;
  return <div className="notice danger" role="alert"><AlertTriangle size={17} aria-hidden="true" /><span>{error instanceof Error ? error.message : String(error)}</span>{onDismiss && <button className="icon-button" aria-label="Dismiss error" onClick={onDismiss}><X size={16} /></button>}</div>;
}
function Code({ value }: { value: unknown }) {
  const full = pretty(value);
  const text = full.slice(0, 32000);
  const tokens = text.split(/("(?:\\.|[^"\\])*"\s*:|"(?:\\.|[^"\\])*"|\b(?:true|false|null)\b|\b-?\d+(?:\.\d+)?\b)/g);
  return <><pre className="code-block" tabIndex={0} aria-label="JSON evidence"><code>{tokens.map((token, index) => <span key={index} className={/^".*":$/.test(token) ? 'json-key' : token.startsWith('"') ? 'json-string' : /^(true|false|null)$/.test(token) ? 'json-literal' : /^-?\d/.test(token) ? 'json-number' : ''}>{token}</span>)}</code></pre>{full.length > text.length && <p className="muted small">Preview limited to 32,000 characters. Download the capsule for the complete payload.</p>}</>;
}

function useProgress(job: Job | undefined, capsuleId: string) {
  const client = useQueryClient();
  const [reconnecting, setReconnecting] = useState(false);
  const jobId = job && active(job) ? job.id : '';
  useEffect(() => {
    if (!jobId) { setReconnecting(false); return; }
    const stream = new EventSource(`/api/v1/jobs/${jobId}/events`);
    stream.onopen = () => setReconnecting(false);
    stream.onmessage = () => { void client.invalidateQueries({ queryKey: ['jobs', capsuleId] }); };
    stream.onerror = () => setReconnecting(true);
    stream.addEventListener('complete', () => { stream.close(); setReconnecting(false); void client.invalidateQueries({ queryKey: ['jobs', capsuleId] }); });
    return () => stream.close();
  }, [jobId, capsuleId, client]);
  return reconnecting;
}

function Timeline({ capsule, selected, onSelect }: { capsule: Capsule; selected: string; onSelect: (id: string) => void }) {
  const [scroll, setScroll] = useState(0);
  const viewport = useRef<HTMLDivElement>(null);
  const rowHeight = 66;
  const total = Math.max(1, ...capsule.actions.map(action => (action.elapsed_ms ?? 0) + (action.duration_ms ?? 0)));
  const timingsRecorded = capsule.actions.some(action => action.duration_ms != null);
  const index = Math.max(0, capsule.actions.findIndex(action => action.id === selected));
  const start = Math.max(0, Math.floor(scroll / rowHeight) - 3);
  const end = Math.min(capsule.actions.length, start + 16);
  useEffect(() => {
    const element = viewport.current;
    if (element && (index * rowHeight < element.scrollTop || (index + 1) * rowHeight > element.scrollTop + element.clientHeight)) element.scrollTop = index * rowHeight;
  }, [index]);
  return <section className="timeline-panel" aria-label="Recorded request timeline">
    <div className="panel-heading"><h2>Request timeline</h2><span className="muted small">{capsule.actions.length} recorded actions</span></div>
    <div className="timeline-axis"><span>Recorded order</span><span>{timingsRecorded ? `0 → ${total.toFixed(1)} ms` : 'Timing not recorded'}</span></div>
    <div className="timeline-scroll" ref={viewport} onScroll={event => setScroll(event.currentTarget.scrollTop)} role="list" aria-label="Recorded requests" onKeyDown={event => { if (event.key === 'ArrowDown' || event.key === 'ArrowUp') { event.preventDefault(); const next = Math.min(capsule.actions.length - 1, Math.max(0, index + (event.key === 'ArrowDown' ? 1 : -1))); onSelect(capsule.actions[next].id); } }}>
      <div style={{ height: capsule.actions.length * rowHeight, position: 'relative' }}>
        {capsule.actions.slice(start, end).map((action, offset) => {
          const failure = action.id === capsule.predicate.action_id;
          const dependencyCount = capsule.dependencies.filter(item => item.scope === action.id).length;
          return <div role="listitem" key={action.id} style={{ position: 'absolute', top: (start + offset) * rowHeight, left: 0, right: 0, height: rowHeight }}>
            <button className={`event-row ${selected === action.id ? 'selected' : ''}`} aria-pressed={selected === action.id} onClick={() => onSelect(action.id)} aria-label={`${action.request.method} ${action.request.path}, ${failure ? 'failure assertion' : action.id}`}>
              <span className={`method ${action.request.method === 'POST' ? 'post' : ''}`}>{action.request.method}</span>
              <span className="event-path"><strong>{action.request.path}</strong><span className="event-caption">{failure ? 'Invariant violated' : dependencyCount ? `${dependencyCount} dependency ${dependencyCount === 1 ? 'call' : 'calls'}` : 'Application request'}</span>{action.duration_ms != null && <span className="timing-track"><span style={{ marginLeft: `${Math.min(95, (action.elapsed_ms ?? 0) / total * 100)}%`, width: `${Math.max(1, action.duration_ms / total * 100)}%` }} /></span>}</span>
              <span className="duration">{action.duration_ms == null ? '—' : action.duration_ms.toFixed(1)}{action.duration_ms != null && <small>ms</small>}</span>
              <span className={`response-code ${failure ? 'failure' : ''}`}>{failure && <AlertTriangle size={12} aria-hidden="true" />}{action.response.status}</span>
              <ChevronRight className="event-chevron" size={15} aria-hidden="true" />
            </button>
          </div>;
        })}
      </div>
    </div>
    <div className="panel-foot"><span><CircleDot size={13} aria-hidden="true" />{timingsRecorded ? 'Actual capture timings' : 'Timings unavailable in this capture'}</span><span>↑ ↓ to select</span></div>
  </section>;
}

function Inspector({ capsule, action, replay }: { capsule: Capsule; action: RecordedAction; replay?: ReplayResult }) {
  const [mode, setMode] = useState<'response' | 'request' | 'replay'>('response');
  const dependencies = capsule.dependencies.filter(item => item.scope === action.id);
  const observed = replay?.responses[action.id];
  const value = mode === 'request' ? action.request.body : mode === 'replay' && observed ? observed.body : action.response.body;
  return <section className="inspector" aria-label="Selected event evidence">
    <div className="panel-heading"><h2>Evidence</h2><Tag tone={action.id === capsule.predicate.action_id ? 'rose' : 'neutral'}>{action.response.status}</Tag></div>
    <div className="inspector-route"><span className="method">{action.request.method}</span><code>{action.request.path}</code></div>
    <div className="segmented" aria-label="Evidence payload"><button aria-pressed={mode === 'response'} onClick={() => setMode('response')}>Recorded response</button><button aria-pressed={mode === 'request'} onClick={() => setMode('request')}>Request</button>{observed && <button aria-pressed={mode === 'replay'} onClick={() => setMode('replay')}>Replayed</button>}</div>
    <Code value={value} />
    <div className="evidence-meta"><span>application/json</span><span>{formatBytes(new TextEncoder().encode(pretty(value)).length)}</span></div>
    {action.id === capsule.predicate.action_id && <div className="assertion"><AlertTriangle size={16} aria-hidden="true" /><div><strong>Failure assertion</strong><code>{capsule.predicate.field} = {pretty(capsule.predicate.equals)}</code><p>Compared explicitly against the healthy value {pretty(capsule.predicate.healthy_equals)}.</p></div></div>}
    <details className="details"><summary>{dependencies.length} recorded dependency {dependencies.length === 1 ? 'call' : 'calls'}</summary>{dependencies.slice(0, 20).map(item => <div className="dependency" key={item.id}><code>{item.method} {item.url}</code><Tag tone={item.error ? 'amber' : 'teal'}>{item.error ?? item.response?.status}</Tag><Code value={item.response?.body ?? { error: item.error }} /></div>)}{dependencies.length > 20 && <p>Showing the first 20. Download the capsule for the remainder.</p>}</details>
    <details className="details"><summary>Capture metadata</summary><Code value={{ action_id: action.id, trace_id: action.trace_id, requires: action.requires, controlled_inputs: capsule.controlled_values.filter(value => value.scope === action.id) }} /></details>
  </section>;
}

function Progress({ job, reconnecting, onCancel }: { job: Job; reconnecting: boolean; onCancel: () => void }) {
  return <div className="job-progress" role="status" aria-live="polite"><LoaderCircle size={18} className="spin" aria-hidden="true" /><div><strong>{job.cancel_requested ? 'Stopping after cleanup…' : job.kind === 'minimize' ? 'Reducing the reproducing scenario' : job.kind === 'explain' ? 'Preparing an evidence-based explanation' : 'Replaying in a clean environment'}</strong><p>{job.progress.stage?.replaceAll('_', ' ') ?? job.state}{job.progress.attempts !== undefined ? ` · ${job.progress.attempts} attempts used` : ''}{reconnecting ? ' · Progress reconnecting; polling remains active' : ''}</p></div><button className="button compact" onClick={onCancel} disabled={job.cancel_requested}><Square size={13} aria-hidden="true" />Cancel</button></div>;
}

function ReductionView({ capsule, jobs, onSelect, onError }: { capsule: Capsule; jobs: Job[]; onSelect: (id: string) => void; onError: (error: unknown) => void }) {
  const client = useQueryClient();
  const completed = jobs.find(job => job.kind === 'minimize' && job.state === 'succeeded');
  const result = completed?.result as Reduction | undefined;
  const save = useMutation({ mutationFn: () => api<{ id: string }>(`/jobs/${completed!.id}/save-capsule`, {}), onSuccess: value => { void client.invalidateQueries({ queryKey: ['capsules'] }); onSelect(value.id); }, onError });
  if (!result) return <div className="empty compact-empty"><Workflow size={34} aria-hidden="true" /><h2>Keep the failure. Remove the noise.</h2><p>Run minimization to find a smaller sequence that still triggers the same assertion. Every candidate starts from a clean fixture.</p><p className="muted small">Three baseline checks and three final checks are included in the attempt budget.</p></div>;
  const retained = new Set(result.capsule.actions.map(action => action.id));
  const verified = !['unstable_baseline', 'validation_failed'].includes(result.reason);
  return <section className="reduction-view">
    <div className="reduction-heading"><div><h2>{result.original_actions} actions reduced to {result.reduced_actions}</h2><p>{result.attempts} execution attempts · {formatBytes(result.original_bytes)} → {formatBytes(result.reduced_bytes)} of request data</p></div><Tag tone={verified ? 'teal' : 'amber'}>{result.reason.replaceAll('_', ' ')}</Tag></div>
    <div className="sequence-legend"><span className="retained-dot" />Retained action<span className="removed-dot" />Removed action</div>
    <div className="sequence-strip">{capsule.actions.map((action, index) => <div key={action.id} className={`sequence-cell ${retained.has(action.id) ? 'retained' : 'removed'}`}><span>{String(index + 1).padStart(2, '0')}</span><strong>{action.request.method}</strong><code>{action.request.path}</code><small>{retained.has(action.id) ? 'Retained' : 'Removed'}</small></div>)}</div>
    <div className="notice"><ShieldCheck size={18} aria-hidden="true" /><span>{verified ? 'The reduced sequence passed repeated checks for the same failure. This is a smaller reproducer, not a claim of proven root cause or global minimality.' : 'This reduction is not verified. Inspect the baseline and final outcomes before using it.'}</span></div>
    <div className="button-row"><button className="button primary" disabled={!verified || save.isPending} onClick={() => save.mutate()}><FolderOpen size={15} aria-hidden="true" />Open reduced capsule</button>{verified && <a className="button" href={`/api/v1/jobs/${completed!.id}/export`}><ArrowDownToLine size={15} aria-hidden="true" />Export reduced test</a>}</div>
    <details className="details"><summary>All verification outcomes</summary><Code value={{ checks: result.checks, stopping_reason: result.reason, execution: result.execution }} /></details>
  </section>;
}

function AIView({ capsule, jobs, onQueued, onReference, onError }: { capsule: Capsule; jobs: Job[]; onQueued: () => void; onReference: (id: string) => void; onError: (error: unknown) => void }) {
  const [provider, setProvider] = useState(() => { try { const value = localStorage.getItem('timeglass.provider'); return value && ['off', 'groq', 'ollama'].includes(value) ? value : 'off'; } catch { return 'off'; } });
  const [model, setModel] = useState('');
  const models = useQuery({ queryKey: ['models', provider], queryFn: () => api<string[]>(`/ai/models?provider=${encodeURIComponent(provider)}`), enabled: provider !== 'off', retry: false, staleTime: 60000 });
  const selectedModel = model && models.data?.includes(model) ? model : models.data?.[0] ?? '';
  const explanation = useMutation({ mutationFn: () => api(`/capsules/${capsule.id}/explanation-jobs`, { provider, model: selectedModel }), onSuccess: onQueued, onError });
  const completed = jobs.find(job => job.kind === 'explain' && job.state === 'succeeded');
  const report = completed?.result as AIResult | undefined;
  return <section className="ai-view">
    <div className="panel-heading"><h2>Explain the evidence</h2><Tag>Optional</Tag></div>
    <p className="muted">Replay determines whether a failure reproduces. AI helps interpret the recorded evidence and labels its hypotheses separately.</p>
    <div className="provider-form"><label>Provider<select value={provider} onChange={event => { setProvider(event.target.value); setModel(''); try { localStorage.setItem('timeglass.provider', event.target.value); } catch { /* Preferences remain available for this session. */ } }}><option value="off">AI off</option><option value="groq">Groq · your free-tier key</option><option value="ollama">Ollama · local models</option></select></label><label>Model<select value={selectedModel} disabled={provider === 'off' || models.isLoading || !models.data?.length} onChange={event => setModel(event.target.value)}><option value="">{models.isLoading ? 'Discovering models…' : 'Select an available model'}</option>{models.data?.map(item => <option key={item} value={item}>{item}</option>)}</select></label><button className="button primary" disabled={provider === 'off' || !selectedModel || explanation.isPending || jobs.some(active)} onClick={() => explanation.mutate()}><Sparkles size={15} aria-hidden="true" />Explain</button></div>
    {provider === 'off' && <div className="notice"><ShieldCheck size={17} aria-hidden="true" /><span>AI is off. Capture, replay, reduction and test export remain fully available.</span></div>}
    {provider === 'groq' && <p className="small muted">Only bounded, redacted evidence is sent when you click Explain. Keys stay on the server. Rate limits never trigger a paid upgrade or provider switch.</p>}
    {provider === 'ollama' && <p className="small muted">Connects to your local Ollama server. Install a model first; cloud fallback is disabled.</p>}
    <ErrorMessage error={models.error} />
    {models.isSuccess && provider !== 'off' && !models.data?.length && <div className="notice amber">No compatible models found. Check the selected provider and local model installation.</div>}
    {report && <div className="report"><div className="report-meta"><Tag tone="teal">{report.provider}</Tag><code>{report.model}</code>{report.cached && <Tag>Cached evidence</Tag>}</div><h3>Observed facts</h3><ul className="facts">{report.report.facts.map((fact, index) => <li key={index}><CheckCircle2 size={16} aria-hidden="true" /><div>{fact.text}<div className="reference-row">{fact.event_ids.map(id => <button className="reference" key={id} onClick={() => onReference(id)}>{id}<ArrowRight size={12} aria-hidden="true" /></button>)}</div></div></li>)}</ul><h3>Hypotheses</h3><ul>{report.report.hypotheses.map((text, index) => <li key={index}>{text}</li>)}</ul><h3>Suggested checks</h3><ul>{report.report.suggested_checks.map((text, index) => <li key={index}>{text}</li>)}</ul>{report.report.missing_evidence.length > 0 && <><h3>Missing evidence</h3><ul>{report.report.missing_evidence.map((text, index) => <li key={index}>{text}</li>)}</ul></>}</div>}
  </section>;
}

function SettingsView({ status }: { status?: SystemStatus }) {
  const client = useQueryClient();
  const collect = useMutation({ mutationFn: (dryRun: boolean) => api<{ artifacts: number; bytes: number; dry_run: boolean }>('/storage/collect', { dry_run: dryRun }), onSuccess: () => { void client.invalidateQueries({ queryKey: ['status'] }); } });
  return <section className="settings-page"><h1>Local workspace</h1><p className="page-description">Your recordings, execution environment and optional AI connections.</p><h2>Services</h2><dl className="settings-list"><div><dt>PostgreSQL</dt><dd><Tag tone={status?.database ? 'teal' : 'amber'}>{status?.database ? 'Connected' : 'Checking'}</Tag></dd></div><div><dt>Docker isolation</dt><dd><Tag tone={status?.docker_ready ? 'teal' : 'amber'}>{status?.docker_ready ? 'Engine ready' : status?.docker_installed ? 'Installed · engine unavailable' : 'Not installed'}</Tag></dd></div><div><dt>Groq credential</dt><dd><Tag tone={status?.groq_configured ? 'teal' : 'neutral'}>{status?.groq_configured ? 'Configured locally' : 'Not configured'}</Tag></dd></div><div><dt>Default execution</dt><dd>Native subprocess · trusted project code</dd></div></dl><div className="notice amber"><Box size={18} aria-hidden="true" /><span>Docker execution is explicit and disables network access for the built-in runner. Native execution does not provide container isolation.</span></div><h2>Artifact storage</h2><p>{status ? `${status.storage.artifacts} artifacts · ${formatBytes(status.storage.bytes)} used of ${formatBytes(status.storage.quota_bytes)}` : 'Checking storage…'}</p><p className="muted">Cleanup only considers unreferenced artifacts older than one hour. Recorded capsules are preserved.</p><div className="button-row"><button className="button" disabled={collect.isPending} onClick={() => collect.mutate(true)}>Preview cleanup</button><button className="button" disabled={collect.isPending} onClick={() => { if (window.confirm('Delete only unreferenced artifacts older than one hour? This cannot be undone.')) collect.mutate(false); }}>Clean up unreferenced artifacts</button></div>{collect.data && <p role="status">{collect.data.dry_run ? 'Eligible for cleanup' : 'Removed'}: {collect.data.artifacts} artifacts ({formatBytes(collect.data.bytes)}).</p>}<ErrorMessage error={collect.error} /><h2>Free by design</h2><p className="muted">PostgreSQL, artifact storage and execution run locally. AI is optional. Groq uses your account’s limits; Ollama uses your own hardware. No paid infrastructure or automatic cloud fallback is required.</p></section>;
}

function SetupView() {
  const snippet = `from timeglass.sdk import CaptureMiddleware, Recorder, RecordingTransport\nfrom timeglass.policy import CapturePolicy\n\nrecorder = Recorder(CapturePolicy(\n    secret_fields=["ssn"],\n    json_paths=["customer.email"],\n))\napp.add_middleware(CaptureMiddleware, recorder=recorder)\n\n# Inject this transport into the application's HTTPX clients.\ntransport = RecordingTransport(recorder, httpx.AsyncHTTPTransport())\n\n# Optional deterministic inputs in application code:\nfrom timeglass.controls import controlled_now, controlled_uuid`;
  return <section className="setup-page"><h1>Capture a supported scenario</h1><p className="page-description">Start with the recorded examples, then instrument your own ASGI application.</p><div className="notice"><BookOpen size={18} aria-hidden="true" /><span>Capture records supported JSON boundaries. A custom application needs an explicitly trusted local fixture adapter to replay its own code; importing a capsule never installs or executes an adapter.</span></div><h2>Instrument the application</h2><pre className="code-block setup-code"><code>{snippet}</code></pre><h2>Upload a bounded capture session</h2><p>Use the API session endpoints to start a capture, upload typed action/dependency batches with an idempotency key, and finalize it with an explicit failure predicate.</p><Code value={{ start: 'POST /api/v1/captures', events: 'POST /api/v1/captures/{id}/events', finalize: 'POST /api/v1/captures/{id}/complete' }} /><h2>Capture guarantees</h2><ul className="readable-list"><li>Sequential actions, explicit prerequisite relationships and supported HTTPX dependency responses.</li><li>Secret fields are redacted before persistence; session size and duration are bounded.</li><li>Clock and UUID replay only cover the explicit Timeglass hooks.</li><li>Missing recordings, unsupported streams and incomplete captures remain visible.</li></ul><a className="button" href="/docs" target="_blank" rel="noreferrer">Open API reference<ArrowRight size={15} aria-hidden="true" /></a></section>;
}

export function App() {
  const client = useQueryClient();
  const [navigation, navigate] = useNavigation();
  const [search, setSearch] = useState('');
  const [example, setExample] = useState('duplicate');
  const [execution, setExecution] = useState('native');
  const [budget, setBudget] = useState(100);
  const [error, setError] = useState<unknown>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const status = useQuery({ queryKey: ['status'], queryFn: () => api<SystemStatus>('/status'), staleTime: 30000, refetchInterval: 60000 });
  const captures = useQuery({ queryKey: ['capsules'], queryFn: () => api<CapsuleSummary[]>('/capsules?limit=100') });
  const capsuleId = navigation.capsule || captures.data?.[0]?.id || '';
  const capsule = useQuery({ queryKey: ['capsule', capsuleId], queryFn: () => api<Capsule>(`/capsules/${capsuleId}`), enabled: !!capsuleId });
  const jobs = useQuery({ queryKey: ['jobs', capsuleId], queryFn: () => api<Job[]>(`/capsules/${capsuleId}/jobs`), enabled: !!capsuleId, refetchInterval: query => query.state.data?.some(active) ? 1000 : false });
  const currentJob = jobs.data?.find(active);
  const reconnecting = useProgress(currentJob, capsuleId);
  const onQueued = () => { setError(null); void client.invalidateQueries({ queryKey: ['jobs', capsuleId] }); };
  const capture = useMutation({ mutationFn: () => api<{ id: string }>(`/demo/capture?defect=${example}`, {}), onSuccess: value => { void client.invalidateQueries({ queryKey: ['capsules'] }); navigate({ capsule: value.id, event: '', section: 'investigations', view: 'timeline' }); setError(null); }, onError: setError });
  const run = useMutation({ mutationFn: ({ kind, fixed }: { kind: 'replays' | 'minimizations'; fixed?: boolean }) => api(`/capsules/${capsuleId}/${kind}`, { execution, budget, fixed: fixed ?? false, simplify_payloads: true }), onSuccess: (_, variables) => { onQueued(); navigate({ capsule: capsuleId, view: variables.kind === 'minimizations' ? 'reduction' : 'timeline' }); }, onError: setError });
  const cancel = useMutation({ mutationFn: () => api(`/jobs/${currentJob!.id}/cancel`, {}), onSuccess: onQueued, onError: setError });
  const importCapture = useMutation({ mutationFn: (data: unknown) => api<{ id: string }>('/capsules', data), onSuccess: value => { void client.invalidateQueries({ queryKey: ['capsules'] }); navigate({ capsule: value.id, event: '', section: 'investigations', view: 'timeline' }); setError(null); }, onError: setError });
  async function upload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    if (file.size > 8 * 1024 * 1024) { setError(new Error('Capsule exceeds the 8 MiB import limit.')); return; }
    try { importCapture.mutate(JSON.parse(await file.text())); } catch { setError(new Error('This file is not valid JSON. Choose a Timeglass capsule.')); }
  }
  const data = capsule.data;
  const selected = data?.actions.find(action => action.id === navigation.event) ?? data?.actions.find(action => action.id === data.predicate.action_id) ?? data?.actions[0];
  const replayJob = jobs.data?.find(job => job.kind === 'replay' && job.state === 'succeeded');
  const replay = replayJob?.result as ReplayResult | undefined;
  const latestJob = jobs.data?.[0];
  const lastFailure = latestJob?.state === 'failed' ? latestJob : undefined;
  const filtered = captures.data?.filter(item => `${item.project} ${item.revision}`.toLowerCase().includes(search.toLowerCase())) ?? [];
  const busy = !!currentJob || run.isPending;
  const view = ['timeline', 'reduction', 'ai', 'history'].includes(navigation.view) ? navigation.view : 'timeline';
  return <div className="app-shell"><a className="skip-link" href="#main">Skip to investigation</a>
    <aside className="rail"><a className="brand" href="#section=investigations"><span className="brand-symbol"><Hourglass size={22} aria-hidden="true" /></span>timeglass<span className="version">v0.1</span></a><div className="workspace-label"><span className="workspace-avatar">L</span><div>Local workspace<small>On your machine</small></div><ShieldCheck size={15} aria-hidden="true" /></div><nav aria-label="Main navigation"><button className={navigation.section === 'investigations' ? 'nav-active' : ''} onClick={() => navigate({ section: 'investigations' })}><Layers3 size={17} aria-hidden="true" />Investigations</button><button className={navigation.section === 'setup' ? 'nav-active' : ''} onClick={() => navigate({ section: 'setup' })}><Code2 size={17} aria-hidden="true" />Capture setup</button><button className={navigation.section === 'settings' ? 'nav-active' : ''} onClick={() => navigate({ section: 'settings' })}><Settings2 size={17} aria-hidden="true" />Settings</button></nav><div className="rail-bottom"><div className="local-status"><span className={`status-dot ${status.data?.database ? 'connected' : ''}`} />{status.isError ? 'Service unavailable' : status.data ? 'Local services connected' : 'Checking services…'}</div><p>No required cloud services.<br />Your evidence stays local with AI off.</p><a href="/docs" target="_blank" rel="noreferrer"><BookOpen size={15} aria-hidden="true" />API reference<ArrowRight size={13} aria-hidden="true" /></a></div></aside>
    <div className="workspace"><header className="topbar"><span><FolderOpen size={15} aria-hidden="true" />Workspace<ChevronRight size={13} aria-hidden="true" /><strong>{navigation.section === 'settings' ? 'Settings' : navigation.section === 'setup' ? 'Capture setup' : 'Investigations'}</strong></span><span className="topbar-right"><Tag tone="teal"><ShieldCheck size={12} aria-hidden="true" />Local first</Tag><button className="icon-button" title="Refresh workspace" aria-label="Refresh workspace" onClick={() => { void client.invalidateQueries(); }}><RefreshCw size={16} /></button></span></header>
    <main id="main"><ErrorMessage error={error || status.error} onDismiss={error ? () => setError(null) : undefined} />
      {navigation.section === 'settings' ? <SettingsView status={status.data} /> : navigation.section === 'setup' ? <SetupView /> : <div className="investigation-layout">
      <aside className="capture-list"><div className="list-heading"><h2>Captures</h2><span>{captures.data?.length ?? '—'}</span></div><label className="search"><Search size={15} aria-hidden="true" /><input aria-label="Search captures" placeholder="Search captures…" value={search} onChange={event => setSearch(event.target.value)} /></label><div className="new-capture"><label className="sr-only" htmlFor="example">Example scenario</label><select id="example" value={example} onChange={event => setExample(event.target.value)}><option value="duplicate">Duplicate webhook</option><option value="timeout">Timeout retry</option><option value="inventory">Inventory oversell</option></select><button className="button" disabled={capture.isPending} onClick={() => capture.mutate()}><Plus size={15} aria-hidden="true" />{capture.isPending ? 'Recording…' : 'Record example'}</button></div><ErrorMessage error={captures.error} /><div className="captures" aria-label="Capture list">{captures.isLoading && <p className="muted list-message">Loading recordings…</p>}{!captures.isLoading && !filtered.length && <p className="muted list-message">{search ? 'No captures match your search.' : 'No captures yet. Record an example or import a capsule.'}</p>}{filtered.map(item => <button className={`capture-item ${capsuleId === item.id ? 'selected' : ''}`} key={item.id} onClick={() => navigate({ capsule: item.id, event: '', view: 'timeline' })}><span className="capture-item-title"><span className="capture-dot" />{item.project}</span><span className="capture-item-meta">{item.actions} actions · {date(item.created_at)}</span><code>{item.id.slice(0, 8)} · {item.revision}</code></button>)}</div><button className="import-button" onClick={() => fileInput.current?.click()} disabled={importCapture.isPending}><Upload size={15} aria-hidden="true" />Import capsule</button><input ref={fileInput} type="file" accept="application/json,.json" hidden onChange={upload} /></aside>
      <div className="investigation-main"><ErrorMessage error={capsule.error || jobs.error} />{capsule.isLoading && capsuleId ? <div className="empty"><LoaderCircle className="spin" size={28} aria-hidden="true" /><h1>Opening capture…</h1></div> : data && selected ? <>
      <div className="investigation-header"><div className="capture-context"><span className="context-icon"><FlaskConical size={17} aria-hidden="true" /></span><span>{fixtureNames[data.fixture] ?? data.project}</span><Tag>Recorded example</Tag><span className="muted">{data.id.slice(0, 8)}</span></div><h1>{titles[data.fixture] ?? 'Investigate this recorded failure.'}</h1><p className="page-description">{data.project} <span>·</span> {data.revision} <span>·</span> Captured {date(data.captured_at)}</p><div className="capture-facts"><Tag tone={data.complete ? 'teal' : 'amber'}>{data.complete ? <Check size={12} aria-hidden="true" /> : <AlertTriangle size={12} aria-hidden="true" />}{data.complete ? 'Capture complete' : 'Incomplete capture'}</Tag><span><Workflow size={14} aria-hidden="true" />{data.actions.length} actions</span><span><Activity size={14} aria-hidden="true" />{data.dependencies.length} dependency calls</span><span><Clock3 size={14} aria-hidden="true" />{data.controlled_values.length ? 'Clock / UUID hooks recorded' : 'No controlled-input hooks'}</span></div></div>
      <div className="actionbar"><div className="button-row"><button className="button primary" disabled={busy || !data.complete} onClick={() => run.mutate({ kind: 'replays' })}><Play size={14} aria-hidden="true" />Replay failure</button><button className="button" disabled={busy || !data.complete} onClick={() => run.mutate({ kind: 'minimizations' })}><Workflow size={15} aria-hidden="true" />Minimize</button><button className="button" disabled={busy || !data.complete} onClick={() => run.mutate({ kind: 'replays', fixed: true })}><ShieldCheck size={15} aria-hidden="true" />Check fixed revision</button><a className="button" href={`/api/v1/capsules/${data.id}/export`}><ArrowDownToLine size={15} aria-hidden="true" />Export test</a></div><label className="execution-select">Execution<select aria-label="Execution mode" value={execution} disabled={busy} onChange={event => setExecution(event.target.value)}><option value="native">Native subprocess</option><option value="docker" disabled={!status.data?.docker_ready}>Docker{status.data?.docker_ready ? '' : ' · engine unavailable'}</option></select></label></div>
      {data.limitations.length > 0 && <div className="notice amber"><AlertTriangle size={17} aria-hidden="true" /><span>{data.limitations.join(' · ')}</span></div>}
      {currentJob && <Progress job={currentJob} reconnecting={reconnecting} onCancel={() => cancel.mutate()} />}
      {lastFailure && <div className="notice danger"><AlertTriangle size={17} aria-hidden="true" /><span>Last failed {lastFailure.kind}: {lastFailure.error}</span></div>}
      {replay && !currentJob && <div className={`replay-summary ${replay.outcome === 'same_failure' ? 'reproduced' : replay.outcome === 'passed' ? 'healthy' : 'uncertain'}`} role="status"><span>{replay.outcome === 'passed' ? <CheckCircle2 size={18} aria-hidden="true" /> : <CircleDot size={18} aria-hidden="true" />}<strong>{replay.outcome === 'same_failure' ? 'Failure reproduced' : replay.outcome === 'passed' ? 'Healthy assertion passed' : replay.outcome.replaceAll('_', ' ')}</strong></span><span>{replay.execution ?? 'Execution mode not recorded'} · {typeof replay.duration_ms === 'number' ? `${replay.duration_ms.toFixed(0)} ms` : 'Timing not recorded'} · {replay.consumed} recordings consumed</span></div>}
      <Tabs.Root value={view} onValueChange={value => navigate({ capsule: data.id, view: value })}><div className="investigation-tabs"><Tabs.List aria-label="Investigation views"><Tabs.Trigger value="timeline"><Activity size={15} aria-hidden="true" />Timeline</Tabs.Trigger><Tabs.Trigger value="reduction"><Workflow size={15} aria-hidden="true" />Reduction</Tabs.Trigger><Tabs.Trigger value="ai"><Sparkles size={15} aria-hidden="true" />AI report</Tabs.Trigger><Tabs.Trigger value="history"><Clock3 size={15} aria-hidden="true" />History</Tabs.Trigger></Tabs.List><a href={`/api/v1/capsules/${data.id}/download`} className="text-link"><FileJson size={14} aria-hidden="true" />Capsule JSON</a></div>
      <Tabs.Content value="timeline"><div className="evidence-workspace"><Timeline capsule={data} selected={selected.id} onSelect={id => navigate({ capsule: data.id, event: id })} /><Inspector capsule={data} action={selected} replay={replay} /></div></Tabs.Content>
      <Tabs.Content value="reduction"><div className="budget-setting"><label>Execution attempt budget<input type="number" min={6} max={1000} value={budget} disabled={busy} onChange={event => setBudget(Math.min(1000, Math.max(6, Number(event.target.value) || 6)))} /></label><span className="muted small">Includes baseline and final verification.</span></div><ReductionView capsule={data} jobs={jobs.data ?? []} onSelect={id => navigate({ capsule: id, event: '', view: 'timeline' })} onError={setError} /></Tabs.Content>
      <Tabs.Content value="ai"><AIView capsule={data} jobs={jobs.data ?? []} onQueued={onQueued} onReference={id => navigate({ capsule: data.id, event: id, view: 'timeline' })} onError={setError} /></Tabs.Content>
      <Tabs.Content value="history"><section className="history"><h2>Execution history</h2>{!jobs.data?.length ? <p className="muted">No execution jobs yet. Replay this capture to start.</p> : jobs.data.map(job => <article className="history-row" key={job.id}><span className="history-kind">{job.kind === 'replay' ? <Play size={15} aria-hidden="true" /> : job.kind === 'explain' ? <Sparkles size={15} aria-hidden="true" /> : <Workflow size={15} aria-hidden="true" />}{job.kind}</span><code>{job.id.slice(0, 8)}</code><span>{date(job.created_at)}</span><Tag tone={job.state === 'succeeded' ? 'teal' : job.state === 'failed' ? 'rose' : 'neutral'}>{job.state}</Tag>{job.error && <p className="history-error">{job.error}</p>}</article>)}</section></Tabs.Content>
      </Tabs.Root><footer className="investigation-footer"><ShieldCheck size={13} aria-hidden="true" /><span>Captured HTTPX calls use recordings. Native mode runs trusted code; Docker mode disables network access.</span></footer>
      </> : !capsuleId && <div className="empty"><Hourglass size={40} aria-hidden="true" /><h1>Make a failure reproducible.</h1><p>Record an example to inspect the evidence, replay the failure and export a smaller test.</p><button className="button primary" disabled={capture.isPending} onClick={() => capture.mutate()}><Plus size={15} aria-hidden="true" />Record example</button></div>}</div>
      </div>}
    </main></div>
  </div>;
}
