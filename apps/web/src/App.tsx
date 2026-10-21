import { useEffect, useRef, useState, type ChangeEvent, type ReactNode } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import * as Tabs from '@radix-ui/react-tabs';
import { Activity, AlertTriangle, ArrowDownToLine, ArrowRight, BookOpen, Check, CheckCircle2, ChevronRight, CircleDot, Clock3, Code2, FileJson, FlaskConical, FolderOpen, Hourglass, Layers3, LoaderCircle, Play, Plus, RefreshCw, Search, Settings2, ShieldCheck, Sparkles, Square, Upload, Workflow, X } from 'lucide-react';
import { api, formatBytes, pretty } from './api';
import { exampleDescriptions, exampleNames, friendlyError, friendlyValue, humanize, outcomeLabels, stepLabel } from './language';
import { active, type AIResult, type Capsule, type CapsuleSummary, type Job, type RecordedAction, type Reduction, type ReplayResult, type SystemStatus } from './types';

type Navigation = { capsule: string; event: string; view: string; section: string };
const readNavigation = (): Navigation => {
  const params = new URLSearchParams(window.location.hash.slice(1));
  return { capsule: params.get('capsule') ?? '', event: params.get('event') ?? '', view: params.get('view') ?? 'timeline', section: params.get('section') ?? 'investigations' };
};
const fixtureNames = exampleNames;
const titles = exampleNames;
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
  return <div className="notice danger" role="alert"><AlertTriangle size={17} aria-hidden="true" /><span>{friendlyError(error)}</span>{onDismiss && <button className="icon-button" aria-label="Dismiss error" onClick={onDismiss}><X size={16} /></button>}</div>;
}
function Code({ value }: { value: unknown }) {
  const full = pretty(value);
  const text = full.slice(0, 32000);
  const tokens = text.split(/("(?:\\.|[^"\\])*"\s*:|"(?:\\.|[^"\\])*"|\b(?:true|false|null)\b|\b-?\d+(?:\.\d+)?\b)/g);
  return <><pre className="code-block" tabIndex={0} aria-label="JSON evidence"><code>{tokens.map((token, index) => <span key={index} className={/^".*":$/.test(token) ? 'json-key' : token.startsWith('"') ? 'json-string' : /^(true|false|null)$/.test(token) ? 'json-literal' : /^-?\d/.test(token) ? 'json-number' : ''}>{token}</span>)}</code></pre>{full.length > text.length && <p className="muted small">Preview limited to 32,000 characters. Download the capsule for the complete payload.</p>}</>;
}

function ReadableData({ value }: { value: unknown }) {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) return <p className="readable-value">{friendlyValue(value)}</p>;
  const entries = Object.entries(value as Record<string, unknown>);
  return <dl className="readable-data">{entries.slice(0, 12).map(([key, item]) => <div key={key}><dt>{humanize(key)}</dt><dd>{friendlyValue(item)}</dd></div>)}{entries.length > 12 && <p className="muted">Open the raw data to see all fields.</p>}</dl>;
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

function Timeline({ capsule, selected, onSelect, technical }: { capsule: Capsule; selected: string; onSelect: (id: string) => void; technical: boolean }) {
  const [scroll, setScroll] = useState(0);
  const viewport = useRef<HTMLDivElement>(null);
  const rowHeight = 80;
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
    <div className="panel-heading"><h2>What happened, step by step</h2><span className="muted small">{capsule.actions.length} steps</span></div>
    <div className="timeline-axis"><span>Select a step to learn more</span><span>{timingsRecorded ? `${total.toFixed(1)} ms recorded` : 'Timing not recorded'}</span></div>
    <div className="timeline-scroll" ref={viewport} onScroll={event => setScroll(event.currentTarget.scrollTop)} role="list" aria-label="Recorded requests" onKeyDown={event => { if (event.key === 'ArrowDown' || event.key === 'ArrowUp') { event.preventDefault(); const next = Math.min(capsule.actions.length - 1, Math.max(0, index + (event.key === 'ArrowDown' ? 1 : -1))); onSelect(capsule.actions[next].id); } }}>
      <div style={{ height: capsule.actions.length * rowHeight, position: 'relative' }}>
        {capsule.actions.slice(start, end).map((action, offset) => {
          const failure = action.id === capsule.predicate.action_id;
          const dependencyCount = capsule.dependencies.filter(item => item.scope === action.id).length;
          return <div role="listitem" key={action.id} style={{ position: 'absolute', top: (start + offset) * rowHeight, left: 0, right: 0, height: rowHeight }}>
            <button className={`event-row ${technical ? 'technical-row' : 'plain-row'} ${selected === action.id ? 'selected' : ''}`} aria-pressed={selected === action.id} onClick={() => onSelect(action.id)} aria-label={`Step ${start + offset + 1}: ${stepLabel(capsule, action)}${failure ? ', problem detected' : ''}`}>
              <span className={`method ${action.request.method === 'POST' ? 'post' : ''}`}>{technical ? action.request.method : String(start + offset + 1).padStart(2, '0')}</span>
              <span className="event-path"><strong>{technical ? action.request.path : stepLabel(capsule, action)}</strong><span className="event-caption">{failure ? 'The problem appears here' : dependencyCount ? `${dependencyCount} saved ${dependencyCount === 1 ? 'reply' : 'replies'} from another service` : 'Recorded app activity'}</span>{action.duration_ms != null && <span className="timing-track"><span style={{ marginLeft: `${Math.min(95, (action.elapsed_ms ?? 0) / total * 100)}%`, width: `${Math.max(1, action.duration_ms / total * 100)}%` }} /></span>}</span>
              <span className="duration">{action.duration_ms == null ? '—' : action.duration_ms.toFixed(1)}{action.duration_ms != null && <small>ms</small>}</span>
              <span className={`response-code ${failure ? 'failure' : ''}`}>{failure ? <AlertTriangle size={16} aria-label="Problem detected" /> : technical ? action.response.status : <Check size={16} aria-label="Step completed" />}</span>
              <ChevronRight className="event-chevron" size={15} aria-hidden="true" />
            </button>
          </div>;
        })}
      </div>
    </div>
    <div className="panel-foot"><span><CircleDot size={13} aria-hidden="true" />Recorded activity</span><span>Use ↑ ↓ to browse</span></div>
  </section>;
}

function Inspector({ capsule, action, replay, technical }: { capsule: Capsule; action: RecordedAction; replay?: ReplayResult; technical: boolean }) {
  const [mode, setMode] = useState<'response' | 'request' | 'replay'>('response');
  const dependencies = capsule.dependencies.filter(item => item.scope === action.id);
  const observed = replay?.responses[action.id];
  const value = mode === 'request' ? action.request.body : mode === 'replay' && observed ? observed.body : action.response.body;
  return <section className="inspector" aria-label="Selected event evidence">
    <div className="panel-heading"><h2>About this step</h2><Tag tone={action.id === capsule.predicate.action_id ? 'rose' : 'neutral'}>{action.id === capsule.predicate.action_id ? 'Problem found' : 'Recorded'}</Tag></div>
    <div className="step-explanation"><h3>{stepLabel(capsule, action)}</h3><p>{action.id === capsule.predicate.action_id ? 'This is the check that detected the recorded problem. Run the example again to confirm whether the same problem returns.' : 'This step is part of the recording. Finding a shorter example checks whether the problem still happens without it.'}</p></div>
    {technical && <div className="inspector-route"><span className="method">{action.request.method}</span><code>{action.request.path}</code></div>}
    <div className="segmented" aria-label="Evidence payload"><button aria-pressed={mode === 'response'} onClick={() => setMode('response')}>Original result</button><button aria-pressed={mode === 'request'} onClick={() => setMode('request')}>Information sent</button>{observed && <button aria-pressed={mode === 'replay'} onClick={() => setMode('replay')}>Latest test result</button>}</div>
    {technical ? <Code value={value} /> : <ReadableData value={value} />}
    {!technical && <details className="details"><summary>Show raw data (JSON)</summary><Code value={value} /></details>}
    <div className="evidence-meta"><span>application/json</span><span>{formatBytes(new TextEncoder().encode(pretty(value)).length)}</span></div>
    {action.id === capsule.predicate.action_id && <div className="assertion"><AlertTriangle size={16} aria-hidden="true" /><div><strong>What we are checking</strong><p>{friendlyValue(capsule.predicate.equals)}</p><p>{capsule.predicate.healthy_equals === null ? 'A passing check finds no problem.' : `A passing check expects: ${friendlyValue(capsule.predicate.healthy_equals)}.`}</p>{technical && <code>{capsule.predicate.field} = {pretty(capsule.predicate.equals)}</code>}</div></div>}
    <details className="details"><summary>Replies from other services ({dependencies.length})</summary><p className="details-help">These saved replies are reused during the test so the app does not contact those services again.</p>{dependencies.slice(0, 20).map(item => <div className="dependency" key={item.id}><code>{item.method} {item.url}</code><Tag tone={item.error ? 'amber' : 'teal'}>{item.error === 'timeout' ? 'Reply took too long' : item.error ?? item.response?.status}</Tag><Code value={item.response?.body ?? { error: item.error }} /></div>)}{dependencies.length > 20 && <p>Showing the first 20. Download the recording for the remainder.</p>}</details>
    <details className="details"><summary>Developer details</summary><Code value={{ action_id: action.id, trace_id: action.trace_id, requires: action.requires, controlled_inputs: capsule.controlled_values.filter(value => value.scope === action.id) }} /></details>
  </section>;
}

function Progress({ job, reconnecting, onCancel }: { job: Job; reconnecting: boolean; onCancel: () => void }) {
  return <div className="job-progress" role="status" aria-live="polite"><LoaderCircle size={18} className="spin" aria-hidden="true" /><div><strong>{job.cancel_requested ? 'Stopping the check…' : job.kind === 'minimize' ? 'Finding a shorter example of the problem' : job.kind === 'explain' ? 'Preparing an explanation of what happened' : job.kind === 'verify_export' ? 'Checking the test file before sharing it' : 'Running the recorded steps again'}</strong><p>{job.progress.stage?.replaceAll('_', ' ') ?? job.state}{job.progress.attempts !== undefined ? ` · ${job.progress.attempts} attempts used` : ''}{reconnecting ? ' · Reconnecting… your check is still saved' : ''}</p></div><button className="button compact" onClick={onCancel} disabled={job.cancel_requested}><Square size={13} aria-hidden="true" />Cancel</button></div>;
}

function ReductionView({ capsule, jobs, onSelect, onError }: { capsule: Capsule; jobs: Job[]; onSelect: (id: string) => void; onError: (error: unknown) => void }) {
  const client = useQueryClient();
  const completed = jobs.find(job => job.kind === 'minimize' && job.state === 'succeeded');
  const result = completed?.result as Reduction | undefined;
  const save = useMutation({ mutationFn: () => api<{ id: string }>(`/jobs/${completed!.id}/save-capsule`, {}), onSuccess: value => { void client.invalidateQueries({ queryKey: ['capsules'] }); onSelect(value.id); }, onError });
  if (!result) return <div className="empty compact-empty"><Workflow size={34} aria-hidden="true" /><h2>Find the steps that matter.</h2><p>Click “Find the shortest example” to remove extra steps while checking that the same problem still happens. Each test starts with a fresh copy.</p><p className="muted small">Timeglass repeats checks before and after removing steps to confirm the result.</p></div>;
  const retained = new Set(result.capsule.actions.map(action => action.id));
  const verified = !['unstable_baseline', 'validation_failed'].includes(result.reason);
  return <section className="reduction-view">
    <div className="reduction-heading"><div><h2>{result.original_actions} steps shortened to {result.reduced_actions}</h2><p>{result.attempts} checks · {formatBytes(result.original_bytes)} → {formatBytes(result.reduced_bytes)} of information sent</p></div><Tag tone={verified ? 'teal' : 'amber'}>{result.reason === 'locally_reduced' ? 'Shorter example confirmed' : result.reason === 'budget_exhausted' ? 'Check limit reached' : humanize(result.reason)}</Tag></div>
    <div className="sequence-legend"><span className="retained-dot" />Step kept<span className="removed-dot" />Step removed</div>
    <div className="sequence-strip">{capsule.actions.map((action, index) => <div key={action.id} className={`sequence-cell ${retained.has(action.id) ? 'retained' : 'removed'}`}><span>{String(index + 1).padStart(2, '0')}</span><strong>{action.request.method}</strong><code>{action.request.path}</code><small>{retained.has(action.id) ? 'Kept' : 'Removed'}</small></div>)}</div>
    <div className="notice"><ShieldCheck size={18} aria-hidden="true" /><span>{verified ? 'This shorter recording still caused the same problem in repeated checks. It helps your developer focus on fewer steps; it does not prove the exact cause.' : 'The shorter recording could not be confirmed. Check the results below before sharing it.'}</span></div>
    <div className="button-row"><button className="button primary" disabled={!verified || save.isPending} onClick={() => save.mutate()}><FolderOpen size={15} aria-hidden="true" />Open the shorter recording</button>{verified && <a className="button" href={`/api/v1/jobs/${completed!.id}/export`}><ArrowDownToLine size={15} aria-hidden="true" />Download the shorter test</a>}</div>
    <details className="details"><summary>Technical details of these checks</summary><Code value={{ checks: result.checks, stopping_reason: result.reason, execution: result.execution }} /></details>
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
    <div className="panel-heading"><h2>Help me understand this problem</h2><Tag>Optional</Tag></div>
    <p className="muted">AI can describe the saved evidence and suggest what to check next. Its possible explanations are suggestions, not confirmed causes.</p>
    <div className="provider-form"><label>AI service<select value={provider} onChange={event => { setProvider(event.target.value); setModel(''); try { localStorage.setItem('timeglass.provider', event.target.value); } catch { /* Preferences remain available for this session. */ } }}><option value="off">AI off</option><option value="groq">Groq · sends evidence to the cloud</option><option value="ollama">Ollama · runs on this computer</option></select></label><label>AI model<select value={selectedModel} disabled={provider === 'off' || models.isLoading || !models.data?.length} onChange={event => setModel(event.target.value)}><option value="">{models.isLoading ? 'Discovering models…' : 'Select an available model'}</option>{models.data?.map(item => <option key={item} value={item}>{item}</option>)}</select></label><button className="button primary" disabled={provider === 'off' || !selectedModel || explanation.isPending || jobs.some(active)} onClick={() => explanation.mutate()}><Sparkles size={15} aria-hidden="true" />Explain what happened</button></div>
    {provider === 'off' && <div className="notice"><ShieldCheck size={17} aria-hidden="true" /><span>AI is off. You can still run every check, shorten recordings and download tests.</span></div>}
    {provider === 'groq' && <p className="small muted">Clicking “Explain what happened” sends a limited copy of the evidence to Groq, with known secret fields removed. Your own account’s limits apply; Timeglass never upgrades your plan.</p>}
    {provider === 'ollama' && <p className="small muted">Uses Ollama on this computer. Install a local model first; Timeglass will not switch to cloud AI automatically.</p>}
    <ErrorMessage error={models.error} />
    {models.isSuccess && provider !== 'off' && !models.data?.length && <div className="notice amber">No AI models are ready. Connect the service or install a local model, then try again.</div>}
    {report && <div className="report"><div className="report-meta"><Tag tone="teal">{report.provider}</Tag><code>{report.model}</code>{report.cached && <Tag>Saved explanation</Tag>}</div><h3>What the evidence shows</h3><ul className="facts">{report.report.facts.map((fact, index) => <li key={index}><CheckCircle2 size={16} aria-hidden="true" /><div>{fact.text}<div className="reference-row">{fact.event_ids.map(id => <button className="reference" key={id} onClick={() => onReference(id)}>{id}<ArrowRight size={12} aria-hidden="true" /></button>)}</div></div></li>)}</ul><h3>Possible explanations</h3><ul>{report.report.hypotheses.map((text, index) => <li key={index}>{text}</li>)}</ul><h3>What to check next</h3><ul>{report.report.suggested_checks.map((text, index) => <li key={index}>{text}</li>)}</ul>{report.report.missing_evidence.length > 0 && <><h3>What we still do not know</h3><ul>{report.report.missing_evidence.map((text, index) => <li key={index}>{text}</li>)}</ul></>}</div>}
  </section>;
}

function SettingsView({ status }: { status?: SystemStatus }) {
  const client = useQueryClient();
  const collect = useMutation({ mutationFn: (dryRun: boolean) => api<{ artifacts: number; bytes: number; dry_run: boolean }>('/storage/collect', { dry_run: dryRun }), onSuccess: () => { void client.invalidateQueries({ queryKey: ['status'] }); } });
  return <section className="settings-page"><h1>Your Timeglass workspace</h1><p className="page-description">Check connections, manage saved files and choose how to use optional AI.</p><h2>Connections</h2><dl className="settings-list">
    <div><dt>Saved recordings</dt><dd><Tag tone={status?.database ? 'teal' : 'amber'}>{status?.database ? 'Ready' : 'Checking connection…'}</Tag></dd></div>
    <div><dt>Protected checks (Docker)</dt><dd><Tag tone={status?.docker_ready ? 'teal' : 'amber'}>{status?.docker_ready ? 'Ready' : status?.docker_installed ? 'Start Docker Desktop' : 'Not connected'}</Tag></dd></div>
    <div><dt>Groq cloud AI</dt><dd><Tag tone={status?.groq_configured ? 'teal' : 'neutral'}>{status?.groq_configured ? 'Key saved on this computer' : 'No key added'}</Tag></dd></div>
    <div><dt>Automatic check location</dt><dd>{status?.docker_ready ? 'Protected Docker environment' : 'This computer'}</dd></div></dl>
    <div className="notice"><ShieldCheck size={18} aria-hidden="true" /><span>{status?.docker_ready ? 'Protected checks run a separate copy of the app with network access turned off. You can choose a different location in Developer view.' : 'Standard checks can run trusted applications on this computer. Start Docker Desktop to enable protected checks.'}</span></div>
    <h2>Space used by your recordings and tests</h2><p>{status ? `${formatBytes(status.storage.bytes)} used of ${formatBytes(status.storage.quota_bytes)} · ${status.storage.artifacts} saved files` : 'Checking storage…'}</p><p className="muted">Cleanup only removes files that are no longer used and are more than an hour old. Saved recordings and checked tests are kept.</p>
    <div className="button-row"><button className="button" disabled={collect.isPending} onClick={() => collect.mutate(true)}>See what can be removed</button><button className="button" disabled={collect.isPending} onClick={() => { if (window.confirm('Permanently remove unused files older than one hour? Saved recordings and checked tests will be kept.')) collect.mutate(false); }}>Remove unused files</button></div>
    {collect.data && <p role="status">{collect.data.dry_run ? 'Files that can be removed' : 'Files removed'}: {collect.data.artifacts} ({formatBytes(collect.data.bytes)}).</p>}<ErrorMessage error={collect.error} />
    <h2>AI is your choice</h2><p>All checks work with AI turned off. In AI explanation, choose Groq to send limited evidence to its cloud service, or Ollama to use an installed model on this computer. Timeglass never switches services automatically.</p><details className="details"><summary>How to connect AI</summary><p className="details-help">For Groq, your developer adds your key to the local .env settings file as GROQ_API_KEY, then restarts Timeglass. For Ollama, install a local model and start Ollama before selecting it in AI explanation. Never put keys in a recording.</p></details>
    <h2>No paid service is required</h2><p>Recordings, tests and storage run locally. Groq follows your own account’s limits; Ollama uses your computer. Timeglass does not upgrade plans or buy credits.</p></section>;
}

function SetupView() {
  const snippet = `import httpx\nfrom timeglass.sdk import CaptureMiddleware, Recorder, RecordingTransport\nfrom timeglass.policy import CapturePolicy\n\nrecorder = Recorder(CapturePolicy(\n    secret_fields=["ssn"],\n    json_paths=["customer.email"],\n))\napp.add_middleware(CaptureMiddleware, recorder=recorder)\n\n# Inject this transport into the application's HTTPX clients.\ntransport = RecordingTransport(recorder, httpx.AsyncHTTPTransport())\n\n# Optional deterministic inputs in application code:\nfrom timeglass.controls import controlled_now, controlled_uuid`;
  return <section className="setup-page"><h1>Get to know Timeglass</h1><p className="page-description">Save what went wrong, try it again and give your developer a smaller example to work with.</p><ol className="getting-started"><li><h2>Start with a sample problem</h2><p>Open Saved problems, choose a sample and click “Try this example.” No code or AI account is needed.</p></li><li><h2>See the steps and check the result</h2><p>Select any step to read its saved result. “Run it again” checks whether the same problem returns.</p></li><li><h2>Share something your developer can use</h2><p>“Find the shortest example” removes extra steps. “Download a test” saves a file your developer can use to check a correction.</p></li></ol><div className="notice"><BookOpen size={18} aria-hidden="true" /><span>Timeglass tests a correction supplied by your developer; it does not edit or fix your application automatically. The included examples already have corrected versions you can try.</span></div><h2>Have a recording from someone else?</h2><p>Use “Open a recording file” in Saved problems. A developer must connect the matching application before Timeglass can run its checks.</p><details className="details setup-developer"><summary>For developers: connect your own application</summary><p>Supported Python ASGI applications need the capture middleware, an HTTPX recording transport, and an explicitly trusted fixture adapter that resets test data. Importing a recording does not install or trust application code.</p><pre className="code-block setup-code"><code>{snippet}</code></pre><h3>Upload a recording</h3><Code value={{ start: 'POST /api/v1/captures', events: 'POST /api/v1/captures/{id}/events', finalize: 'POST /api/v1/captures/{id}/complete' }} /><p>Only supported sequential JSON requests and configured time/UUID hooks are recorded. Missing data remains visible.</p><a className="button" href="/docs" target="_blank" rel="noreferrer">Open API documentation<ArrowRight size={15} aria-hidden="true" /></a></details></section>;
}

function WorkflowGuide({ jobs, onRun, busy, capsule }: { jobs: Job[]; onRun: (kind: 'replays' | 'minimizations' | 'export-checks', fixed?: boolean) => void; busy: boolean; capsule: Capsule }) {
  const reproduced = jobs.some(job => job.kind === 'replay' && job.state === 'succeeded' && (job.result as ReplayResult)?.outcome === 'same_failure');
  const reducedJob = jobs.find(job => job.kind === 'minimize' && job.state === 'succeeded' && !['unstable_baseline', 'validation_failed'].includes((job.result as Reduction)?.reason));
  const verifiedExport = jobs.find(job => job.kind === 'verify_export' && job.state === 'succeeded');
  const fixed = jobs.some(job => job.kind === 'replay' && job.state === 'succeeded' && (job.result as ReplayResult)?.outcome === 'passed');
  const steps = [
    { title: 'Run it again', description: 'Check whether the same problem returns.', done: reproduced, action: () => onRun('replays') },
    { title: 'Find the shortest example', description: 'Remove extra steps while keeping the problem.', done: !!reducedJob, action: () => onRun('minimizations') },
    { title: 'Check the fix', description: 'Try the corrected version provided by your developer.', done: fixed, action: () => onRun('replays', true) },
    { title: verifiedExport ? 'Download the checked test' : 'Prepare a test', description: verifiedExport ? 'The exported test caught the problem and passed with the fix.' : 'Check the exported test before sharing it.', done: !!verifiedExport, action: verifiedExport ? undefined : () => onRun('export-checks') },
  ];
  const next = !reproduced ? 0 : !reducedJob ? 1 : !fixed ? 2 : 3;
  return <section className="workflow-guide" aria-label="How to investigate this problem">
    <div className="guide-heading"><h2>From a problem to a repeatable test</h2><span>Follow the steps, or explore below.</span></div>
    <ol>{steps.map((step, index) => <li key={step.title} className={step.done ? 'done' : index === next ? 'current' : ''}><span className="guide-number">{step.done ? <Check size={15} aria-label="Completed" /> : index + 1}</span><div>{step.action ? <button disabled={busy || !capsule.complete} onClick={step.action}>{step.title}<ArrowRight size={14} aria-hidden="true" /></button> : <a href={verifiedExport ? `/api/v1/jobs/${verifiedExport.id}/export` : `/api/v1/capsules/${capsule.id}/export`}>{step.title}<ArrowDownToLine size={14} aria-hidden="true" /></a>}<p>{step.description}</p></div></li>)}</ol>
  </section>;
}

export function App() {
  const client = useQueryClient();
  const [navigation, navigate] = useNavigation();
  const [search, setSearch] = useState('');
  const [settledSearch, setSettledSearch] = useState('');
  const [filters, setFilters] = useState({ project: '', revision: '', complete: '', outcome: '', recorded_after: '' });
  const [page, setPage] = useState(0);
  useEffect(() => { const timer = window.setTimeout(() => { setSettledSearch(search); setPage(0); }, 200); return () => window.clearTimeout(timer); }, [search]);
  const changeFilter = (key: keyof typeof filters, value: string) => { setFilters(previous => ({ ...previous, [key]: value })); setPage(0); };
  const filterParams = new URLSearchParams({ limit: '100', offset: String(page * 100), q: settledSearch });
  Object.entries(filters).forEach(([key, value]) => { if (value) filterParams.set(key, key === 'recorded_after' ? new Date(value).toISOString() : value); });
  const [example, setExample] = useState('duplicate');
  const [executionChoice, setExecution] = useState('auto');
  const [technical, setTechnical] = useState(() => { try { return localStorage.getItem('timeglass.developerView') === 'true'; } catch { return false; } });
  const [budget, setBudget] = useState(100);
  const [error, setError] = useState<unknown>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const status = useQuery({ queryKey: ['status'], queryFn: () => api<SystemStatus>('/status'), staleTime: 30000, refetchInterval: 60000 });
  const execution = executionChoice === 'auto' ? status.data?.docker_ready ? 'docker' : 'native' : executionChoice;
  const captures = useQuery({ queryKey: ['capsules', filterParams.toString()], queryFn: () => api<CapsuleSummary[]>(`/capsules?${filterParams}`) });
  const capsuleId = navigation.capsule || captures.data?.[0]?.id || '';
  const capsule = useQuery({ queryKey: ['capsule', capsuleId], queryFn: () => api<Capsule>(`/capsules/${capsuleId}`), enabled: !!capsuleId });
  const jobs = useQuery({ queryKey: ['jobs', capsuleId], queryFn: () => api<Job[]>(`/capsules/${capsuleId}/jobs`), enabled: !!capsuleId, refetchInterval: query => query.state.data?.some(active) ? 1000 : false });
  const currentJob = jobs.data?.find(active);
  const reconnecting = useProgress(currentJob, capsuleId);
  const onQueued = () => { setError(null); void client.invalidateQueries({ queryKey: ['jobs', capsuleId] }); };
  const capture = useMutation({ mutationFn: () => api<{ id: string }>(`/demo/capture?defect=${example}`, {}), onSuccess: value => { void client.invalidateQueries({ queryKey: ['capsules'] }); navigate({ capsule: value.id, event: '', section: 'investigations', view: 'timeline' }); setError(null); }, onError: setError });
  const run = useMutation({ mutationFn: ({ kind, fixed }: { kind: 'replays' | 'minimizations' | 'export-checks'; fixed?: boolean }) => api(`/capsules/${capsuleId}/${kind}`, kind === 'export-checks' ? { source_job: jobs.data?.find(job => job.kind === 'minimize' && job.state === 'succeeded' && !['unstable_baseline', 'validation_failed'].includes((job.result as Reduction)?.reason))?.id } : { execution, budget, fixed: fixed ?? false, simplify_payloads: true }), onSuccess: (_, variables) => { onQueued(); navigate({ capsule: capsuleId, view: variables.kind === 'minimizations' ? 'reduction' : 'timeline' }); }, onError: setError });
  const cancel = useMutation({ mutationFn: () => api(`/jobs/${currentJob!.id}/cancel`, {}), onSuccess: onQueued, onError: setError });
  const importCapture = useMutation({ mutationFn: (data: unknown) => api<{ id: string }>('/capsules', data), onSuccess: value => { void client.invalidateQueries({ queryKey: ['capsules'] }); navigate({ capsule: value.id, event: '', section: 'investigations', view: 'timeline' }); setError(null); }, onError: setError });
  async function upload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    if (file.size > 8 * 1024 * 1024) { setError(new Error('Capsule exceeds the 8 MB file limit.')); return; }
    try { importCapture.mutate(JSON.parse(await file.text())); } catch { setError(new Error('This file could not be read. Choose a Timeglass recording (.json).')); }
  }
  const data = capsule.data;
  const selected = data?.actions.find(action => action.id === navigation.event) ?? data?.actions.find(action => action.id === data.predicate.action_id) ?? data?.actions[0];
  const replayJob = jobs.data?.find(job => job.kind === 'replay' && job.state === 'succeeded');
  const replay = replayJob?.result as ReplayResult | undefined;
  const latestJob = jobs.data?.[0];
  const lastFailure = latestJob?.state === 'failed' ? latestJob : undefined;
  const filtered = captures.data ?? [];
  const busy = !!currentJob || run.isPending || status.isPending;
  const view = ['timeline', 'reduction', 'ai', 'history'].includes(navigation.view) ? navigation.view : 'timeline';
  return <div className="app-shell"><a className="skip-link" href="#main">Skip to the problem</a>
    <aside className="rail"><a className="brand" href="#section=investigations"><span className="brand-symbol"><Hourglass size={22} aria-hidden="true" /></span>timeglass<span className="version">v0.1</span></a><div className="workspace-label"><span className="workspace-avatar">L</span><div>Local workspace<small>On your machine</small></div><ShieldCheck size={15} aria-hidden="true" /></div><nav aria-label="Main navigation"><button className={navigation.section === 'investigations' ? 'nav-active' : ''} onClick={() => navigate({ section: 'investigations' })}><Layers3 size={17} aria-hidden="true" />Saved problems</button><button className={navigation.section === 'setup' ? 'nav-active' : ''} onClick={() => navigate({ section: 'setup' })}><Code2 size={17} aria-hidden="true" />Getting started</button><button className={navigation.section === 'settings' ? 'nav-active' : ''} onClick={() => navigate({ section: 'settings' })}><Settings2 size={17} aria-hidden="true" />Settings</button></nav><div className="rail-bottom"><div className="local-status"><span className={`status-dot ${status.data?.database ? 'connected' : ''}`} />{status.isError ? 'Service unavailable' : status.data ? 'Local services connected' : 'Checking services…'}</div><p>No required cloud services.<br />Your evidence stays local with AI off.</p><a href="/docs" target="_blank" rel="noreferrer"><BookOpen size={15} aria-hidden="true" />API reference<ArrowRight size={13} aria-hidden="true" /></a></div></aside>
    <div className="workspace"><header className="topbar"><span><FolderOpen size={15} aria-hidden="true" />Workspace<ChevronRight size={13} aria-hidden="true" /><strong>{navigation.section === 'settings' ? 'Settings' : navigation.section === 'setup' ? 'Getting started' : 'Saved problems'}</strong></span><span className="topbar-right"><Tag tone="teal"><ShieldCheck size={12} aria-hidden="true" />Local first</Tag><button className="icon-button" title="Refresh workspace" aria-label="Refresh workspace" onClick={() => { void client.invalidateQueries(); }}><RefreshCw size={16} /></button></span></header>
    <main id="main"><ErrorMessage error={error || status.error} onDismiss={error ? () => setError(null) : undefined} />
      {navigation.section === 'settings' ? <SettingsView status={status.data} /> : navigation.section === 'setup' ? <SetupView /> : <div className="investigation-layout">
      <aside className="capture-list"><div className="list-heading"><h2>Recordings</h2><span>{captures.data?.length ?? '—'}</span></div><label className="search"><Search size={15} aria-hidden="true" /><input aria-label="Search recordings" placeholder="Search recordings…" value={search} onChange={event => setSearch(event.target.value)} /></label><details className="recording-filters"><summary>Filter recordings</summary><label>App name<input value={filters.project} onChange={event => changeFilter('project', event.target.value)} placeholder="Exact app name" /></label><label>App version<input value={filters.revision} onChange={event => changeFilter('revision', event.target.value)} placeholder="Exact version" /></label><label>Recording<select value={filters.complete} onChange={event => changeFilter('complete', event.target.value)}><option value="">Any recording</option><option value="true">Ready for checks</option><option value="false">Some steps missing</option></select></label><label>Checks<select value={filters.outcome} onChange={event => changeFilter('outcome', event.target.value)}><option value="">Any result</option><option value="same_failure">Problem happened again</option><option value="passed">A fix passed</option><option value="untried">Not tested yet</option></select></label><label>Recorded after<input type="date" value={filters.recorded_after} onChange={event => changeFilter('recorded_after', event.target.value)} /></label><button className="button" onClick={() => { setFilters({ project:'', revision:'', complete:'', outcome:'', recorded_after:'' }); setSearch(''); setPage(0); }}>Clear filters</button></details><div className="new-capture"><label className="sr-only" htmlFor="example">Try a sample problem</label><select id="example" value={example} onChange={event => setExample(event.target.value)}><option value="duplicate">Order created twice</option><option value="timeout">Order repeated after a delay</option><option value="inventory">Not enough stock</option></select><button className="button" disabled={capture.isPending} onClick={() => capture.mutate()}><Plus size={15} aria-hidden="true" />{capture.isPending ? 'Creating recording…' : 'Try this example'}</button></div><ErrorMessage error={captures.error} /><div className="captures" aria-label="Saved recordings">{captures.isLoading && <p className="muted list-message">Loading recordings…</p>}{!captures.isLoading && !filtered.length && <p className="muted list-message">{search ? 'No recordings match your search.' : 'No recordings yet. Try an example or open a recording file.'}</p>}{filtered.map(item => <button className={`capture-item ${capsuleId === item.id ? 'selected' : ''}`} key={item.id} onClick={() => navigate({ capsule: item.id, event: '', view: 'timeline' })}><span className="capture-item-title"><span className="capture-dot" />{item.fixture ? exampleNames[item.fixture] ?? item.project : item.project}</span><span className="capture-item-meta">{item.actions} steps · {date(item.created_at)}</span><code>{item.id.slice(0, 8)} · {item.revision}</code></button>)}</div>{(page > 0 || filtered.length === 100) && <div className="recording-pages"><button className="button" disabled={page === 0} onClick={() => setPage(value => value - 1)}>Newer</button><button className="button" disabled={filtered.length < 100} onClick={() => setPage(value => value + 1)}>Older</button></div>}<button className="import-button" onClick={() => fileInput.current?.click()} disabled={importCapture.isPending}><Upload size={15} aria-hidden="true" />Open a recording file</button><input ref={fileInput} type="file" accept="application/json,.json" hidden onChange={upload} /></aside>
      <div className="investigation-main"><ErrorMessage error={capsule.error || jobs.error} />{capsule.isLoading && capsuleId ? <div className="empty"><LoaderCircle className="spin" size={28} aria-hidden="true" /><h1>Opening recording…</h1></div> : data && selected ? <>
      <div className="investigation-header"><div className="capture-context"><span className="context-icon"><FlaskConical size={17} aria-hidden="true" /></span><span>{fixtureNames[data.fixture] ?? data.project}</span><Tag>{data.project.endsWith('-demo') || ['payment-retry','inventory-consistency'].includes(data.project) ? 'Sample problem' : 'Saved recording'}</Tag><span className="muted">{data.id.slice(0, 8)}</span></div><h1>{titles[data.fixture] ?? 'Investigate this recorded failure.'}</h1><p className="problem-description">{exampleDescriptions[data.fixture] ?? 'Follow the saved steps, check the result and share a repeatable test with your developer.'}</p><p className="page-description">{data.project} <span>·</span> {data.revision} <span>·</span> Captured {date(data.captured_at)}</p><div className="capture-facts"><Tag tone={data.complete ? 'teal' : 'amber'}>{data.complete ? <Check size={12} aria-hidden="true" /> : <AlertTriangle size={12} aria-hidden="true" />}{data.complete ? 'Ready to test' : 'Some steps are missing'}</Tag><span><Workflow size={14} aria-hidden="true" />{data.actions.length} steps</span><span><Activity size={14} aria-hidden="true" />{data.dependencies.length} saved service replies</span>{technical && <span><Clock3 size={14} aria-hidden="true" />{data.controlled_values.length ? 'Clock / UUID values recorded' : 'No clock / UUID recordings'}</span>}</div></div>
      <WorkflowGuide capsule={data} jobs={jobs.data ?? []} busy={busy} onRun={(kind, fixed) => run.mutate({ kind, fixed })} />
      <div className="view-options"><label className="developer-toggle"><input type="checkbox" checked={technical} onChange={event => { setTechnical(event.target.checked); try { localStorage.setItem("timeglass.developerView", String(event.target.checked)); } catch { /* Keep the session preference. */ } }} /><Code2 size={16} aria-hidden="true" />Developer view<span>Show routes, codes and raw data</span></label></div>
      {technical && <div className="actionbar"><div className="button-row"><button className="button primary" disabled={busy || !data.complete} onClick={() => run.mutate({ kind: 'replays' })}><Play size={14} aria-hidden="true" />Run it again</button><button className="button" disabled={busy || !data.complete} onClick={() => run.mutate({ kind: 'minimizations' })}><Workflow size={15} aria-hidden="true" />Find the shortest example</button><button className="button" disabled={busy || !data.complete} onClick={() => run.mutate({ kind: 'replays', fixed: true })}><ShieldCheck size={15} aria-hidden="true" />Check the fix</button><a className="button" href={`/api/v1/capsules/${data.id}/export`}><ArrowDownToLine size={15} aria-hidden="true" />Download a test</a></div><label className="execution-select">Run checks<select aria-label="Where checks run" value={execution} disabled={busy} onChange={event => setExecution(event.target.value)}><option value="native">On this computer</option><option value="docker" disabled={!status.data?.docker_ready}>Protected environment (Docker){status.data?.docker_ready ? '' : ' · not available'}</option></select></label></div>}
      {data.limitations.length > 0 && <div className="notice amber"><AlertTriangle size={17} aria-hidden="true" /><span>{data.limitations.join(' · ')}</span></div>}
      {currentJob && <Progress job={currentJob} reconnecting={reconnecting} onCancel={() => cancel.mutate()} />}
      {lastFailure && <div className="notice danger"><AlertTriangle size={17} aria-hidden="true" /><span>This check could not finish: {friendlyError(lastFailure.error)}</span></div>}
      {replay && !currentJob && <div className={`replay-summary ${replay.outcome === 'same_failure' ? 'reproduced' : replay.outcome === 'passed' ? 'healthy' : 'uncertain'}`} role="status"><span>{replay.outcome === 'passed' ? <CheckCircle2 size={18} aria-hidden="true" /> : <CircleDot size={18} aria-hidden="true" />}<strong>{outcomeLabels[replay.outcome]}</strong></span><span>{replay.execution?.includes('docker') ? 'Protected check' : 'Local check'} · {typeof replay.duration_ms === 'number' ? `${replay.duration_ms.toFixed(0)} ms` : 'Timing not recorded'} · {replay.consumed} saved service {replay.consumed === 1 ? 'reply' : 'replies'} used</span></div>}
      <Tabs.Root value={view} onValueChange={value => navigate({ capsule: data.id, view: value })}><div className="investigation-tabs"><Tabs.List aria-label="Investigation views"><Tabs.Trigger value="timeline"><Activity size={15} aria-hidden="true" />What happened</Tabs.Trigger><Tabs.Trigger value="reduction"><Workflow size={15} aria-hidden="true" />Shorter example</Tabs.Trigger><Tabs.Trigger value="ai"><Sparkles size={15} aria-hidden="true" />AI explanation</Tabs.Trigger><Tabs.Trigger value="history"><Clock3 size={15} aria-hidden="true" />History</Tabs.Trigger></Tabs.List><a href={`/api/v1/capsules/${data.id}/download`} className="text-link"><FileJson size={14} aria-hidden="true" />Save recording (.json)</a></div>
      <Tabs.Content value="timeline"><div className="evidence-workspace"><Timeline technical={technical} capsule={data} selected={selected.id} onSelect={id => navigate({ capsule: data.id, event: id })} /><Inspector technical={technical} capsule={data} action={selected} replay={replay} /></div></Tabs.Content>
      <Tabs.Content value="reduction"><div className="budget-setting"><label>Maximum checks<input type="number" min={6} max={1000} value={budget} disabled={busy} onChange={event => setBudget(Math.min(1000, Math.max(6, Number(event.target.value) || 6)))} /></label><span className="muted small">Includes repeated checks before and after removing steps.</span></div><ReductionView capsule={data} jobs={jobs.data ?? []} onSelect={id => navigate({ capsule: id, event: '', view: 'timeline' })} onError={setError} /></Tabs.Content>
      <Tabs.Content value="ai"><AIView capsule={data} jobs={jobs.data ?? []} onQueued={onQueued} onReference={id => navigate({ capsule: data.id, event: id, view: 'timeline' })} onError={setError} /></Tabs.Content>
      <Tabs.Content value="history"><section className="history"><h2>Past checks</h2>{!jobs.data?.length ? <p className="muted">No checks yet. Click “Run it again” to get started.</p> : jobs.data.map(job => <article className="history-row" key={job.id}><span className="history-kind">{job.kind === 'replay' ? <Play size={15} aria-hidden="true" /> : job.kind === 'explain' ? <Sparkles size={15} aria-hidden="true" /> : <Workflow size={15} aria-hidden="true" />}{job.kind === 'replay' ? 'Run again' : job.kind === 'minimize' ? 'Shorter example' : job.kind === 'verify_export' ? 'Check exported test' : 'AI explanation'}</span><code>{job.id.slice(0, 8)}</code><span>{date(job.created_at)}</span><Tag tone={job.state === 'succeeded' ? 'teal' : job.state === 'failed' ? 'rose' : 'neutral'}>{({ queued: 'Waiting', running: 'Checking…', succeeded: 'Completed', failed: 'Could not finish', cancelled: 'Stopped' })[job.state]}</Tag>{job.error && <p className="history-error">{job.error}</p>}</article>)}</section></Tabs.Content>
      </Tabs.Root><footer className="investigation-footer"><ShieldCheck size={13} aria-hidden="true" /><span>Tests reuse saved replies from other services. Your recordings stay on this computer. AI is optional.</span></footer>
      </> : !capsuleId && <div className="empty"><Hourglass size={40} aria-hidden="true" /><h1>Understand what went wrong.</h1><p>Try a sample problem, see what happened, then save a test your developer can use to check the fix.</p><button className="button primary" disabled={capture.isPending} onClick={() => capture.mutate()}><Plus size={15} aria-hidden="true" />Try an example</button></div>}</div>
      </div>}
    </main></div>
  </div>;
}
