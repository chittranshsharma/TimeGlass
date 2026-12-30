import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, demo, formatBytes } from './api';
import { date, exampleDescriptions, exampleNames, friendlyError, jobNames, outcomeLabels, samples } from './language';
import { proves } from './story';
import { active, type AIResult, type Capsule, type Comparison, type Job, type Reduction, type ReplayResult, type SystemStatus } from './types';
import { Code, ErrorMessage, Notice, Tag } from './ui';

export function Samples({ busy, onRecord }: { busy: string | null; onRecord: (defect: string) => void }) {
  return <section className="welcome">
    <h1>Start with a sample bug</h1>
    <p className="lede">Pick a sample. Timeglass runs a small faulty app, records what happens and opens the recording. Nothing leaves this computer.</p>
    <ul>{samples.map(sample => <li key={sample.defect}><button disabled={busy !== null} onClick={() => onRecord(sample.defect)}><strong>{exampleNames[sample.fixture]}</strong><span>{busy === sample.defect ? 'Recording it now…' : exampleDescriptions[sample.fixture]}</span></button></li>)}</ul>
  </section>;
}

const readProvider = () => { try { const value = localStorage.getItem('timeglass.provider'); return value && ['off', 'groq', 'ollama'].includes(value) ? value : 'off'; } catch { return 'off'; } };

export function AIView({ capsule, jobs, onQueued, onReference, onError }: { capsule: Capsule; jobs: Job[]; onQueued: () => void; onReference: (id: string) => void; onError: (error: unknown) => void }) {
  const [provider, setProvider] = useState(readProvider);
  const [model, setModel] = useState('');
  const models = useQuery({ queryKey: ['models', provider], queryFn: () => api<string[]>(`/ai/models?provider=${encodeURIComponent(provider)}`), enabled: provider !== 'off', retry: false, staleTime: 60000 });
  const selectedModel = model && models.data?.includes(model) ? model : models.data?.[0] ?? '';
  const explanation = useMutation({ mutationFn: () => api(`/capsules/${capsule.id}/explanation-jobs`, { provider, model: selectedModel }), onSuccess: onQueued, onError });
  const report = jobs.find(job => job.kind === 'explain' && job.state === 'succeeded')?.result as AIResult | undefined;
  const choose = (value: string) => { setProvider(value); setModel(''); try { localStorage.setItem('timeglass.provider', value); } catch { /* The choice still applies to this session. */ } };
  if (demo) return <div className="empty"><h2>AI is part of the installed app</h2><p>It is optional. This demo makes no AI requests and shows only recorded checks.</p></div>;
  return <section className="ai-view">
    <h2>Ask AI to describe the evidence</h2>
    <p className="muted">Optional. AI can summarise what was saved and suggest what to check next. Its explanations are suggestions, not confirmed causes.</p>
    <div className="provider-form">
      <label>AI service<select value={provider} onChange={event => choose(event.target.value)}><option value="off">AI off</option><option value="groq">Groq (sends evidence to the cloud)</option><option value="ollama">Ollama (runs on this computer)</option></select></label>
      <label>AI model<select value={selectedModel} disabled={provider === 'off' || models.isLoading || !models.data?.length} onChange={event => setModel(event.target.value)}><option value="">{models.isLoading ? 'Looking for models…' : 'Select an available model'}</option>{models.data?.map(item => <option key={item} value={item}>{item}</option>)}</select></label>
      <button className="button" disabled={provider === 'off' || !selectedModel || explanation.isPending || jobs.some(active)} onClick={() => explanation.mutate()}>Explain what happened</button>
    </div>
    {provider === 'off' && <p className="muted small">AI is off. Every check and download works without it.</p>}
    {provider === 'groq' && <p className="muted small">“Explain what happened” sends a limited copy of the evidence to Groq, with known secret fields removed. Your own account’s limits apply.</p>}
    {provider === 'ollama' && <p className="muted small">Uses Ollama on this computer. Install a local model first. Timeglass will not switch to cloud AI.</p>}
    <ErrorMessage error={models.error} />
    {models.isSuccess && provider !== 'off' && !models.data?.length && <Notice>No AI models are ready. Connect the service or install a local model, then try again.</Notice>}
    {report && <div className="report">
      <p className="muted small">Written by {report.provider}, <code>{report.model}</code>{report.cached && ' (saved explanation)'}</p>
      <h3>What the evidence shows</h3><ul>{report.report.facts.map((fact, index) => <li key={index}>{fact.text}<div className="reference-row">{fact.event_ids.map(id => <button className="reference" key={id} onClick={() => onReference(id)}>Step {capsule.actions.findIndex(action => action.id === id) + 1 || id}</button>)}</div></li>)}</ul>
      <h3>Possible explanations</h3><ul>{report.report.hypotheses.map((text, index) => <li key={index}>{text}</li>)}</ul>
      <h3>What to check next</h3><ul>{report.report.suggested_checks.map((text, index) => <li key={index}>{text}</li>)}</ul>
      {report.report.missing_evidence.length > 0 && <><h3>What we still do not know</h3><ul>{report.report.missing_evidence.map((text, index) => <li key={index}>{text}</li>)}</ul></>}
    </div>}
  </section>;
}

const states = { queued: 'Waiting', running: 'Checking', succeeded: 'Finished', failed: 'Could not finish', cancelled: 'Stopped' };
function finding(job: Job): string {
  if (job.state !== 'succeeded') return job.error ? friendlyError(job.error) : '';
  if (job.kind === 'replay') return outcomeLabels[(job.result as ReplayResult).outcome];
  if (job.kind === 'compare') return proves(job.result as Comparison) ? 'Same bug in the broken version, and the fixed version passes' : 'The fix is not proven';
  if (job.kind === 'verify_export') return 'The test fails on the broken version and passes on the fixed one';
  if (job.kind === 'explain') return 'Explanation saved';
  const result = job.result as Reduction;
  return ['unstable_baseline', 'validation_failed'].includes(result.reason) ? 'No shorter version was confirmed' : `${result.original_actions} steps to ${result.reduced_actions}, in ${result.attempts} checks`;
}

export function HistoryView({ jobs }: { jobs: Job[] }) {
  if (!jobs.length) return <div className="empty"><h2>No checks yet</h2><p>Every check you run on this recording is listed here.</p></div>;
  return <ul className="history">{jobs.map(job => <li key={job.id}>
    <strong>{jobNames[job.kind]}</strong><span className={job.state === 'failed' ? 'rose-text' : 'muted'}>{finding(job)}</span>
    <Tag tone={job.state === 'failed' ? 'rose' : 'neutral'}>{states[job.state]}</Tag><time className="muted small" dateTime={job.created_at}>{date(job.created_at)}</time>
  </li>)}</ul>;
}

export function SettingsView({ status }: { status?: SystemStatus }) {
  const client = useQueryClient();
  const collect = useMutation({ mutationFn: (dryRun: boolean) => api<{ artifacts: number; bytes: number; dry_run: boolean }>('/storage/collect', { dry_run: dryRun }), onSuccess: () => { void client.invalidateQueries({ queryKey: ['status'] }); } });
  const docker = status?.runner_ready ? 'Ready' : status?.docker_ready ? 'Running, but the Timeglass image is not built' : status?.docker_installed ? 'Installed, not running' : 'Not installed';
  return <section className="page"><h1>Settings</h1>
    <h2>Connections</h2>
    <dl className="settings-list">
      <div><dt>Recordings</dt><dd>{!status ? 'Checking…' : status.database ? `Saved in ${status.database_kind === 'sqlite' ? 'a file on this computer (SQLite)' : 'PostgreSQL'}` : 'The database is not responding'}</dd></div>
      <div><dt>Where checks run</dt><dd>{status?.runner_ready ? 'In a protected Docker container' : 'On this computer'}</dd></div>
      <div><dt>Docker</dt><dd>{status ? docker : 'Checking…'}</dd></div>
      <div><dt>Groq cloud AI</dt><dd>{status?.groq_configured ? 'Key saved on this computer' : 'No key added'}</dd></div>
    </dl>
    <p className="muted">{status?.runner_ready ? 'Protected checks run a separate copy of the app with network access turned off. Developer view lets you choose another location.' : 'Checks on this computer only run the built-in samples and apps you have explicitly trusted. Docker is optional and adds stronger isolation.'}</p>
    <h2>Space used</h2>
    <p>{status ? `${formatBytes(status.storage.bytes)} of ${formatBytes(status.storage.quota_bytes)}, in ${status.storage.artifacts} files` : 'Checking…'}</p>
    <p className="muted">Cleanup only removes files that nothing uses and that are more than an hour old. Recordings and checked tests are kept.</p>
    <div className="button-row"><button className="button" disabled={collect.isPending} onClick={() => collect.mutate(true)}>See what can be removed</button><button className="button" disabled={collect.isPending} onClick={() => { if (window.confirm('Permanently remove unused files older than one hour? Saved recordings and checked tests will be kept.')) collect.mutate(false); }}>Remove unused files</button></div>
    {collect.data && <p role="status">{collect.data.dry_run ? 'Can be removed' : 'Removed'}: {collect.data.artifacts} files, {formatBytes(collect.data.bytes)}.</p>}<ErrorMessage error={collect.error} />
    <h2>AI is optional</h2>
    <p className="muted">Nothing needs AI. For Groq, add your own key to the local .env file as GROQ_API_KEY and restart Timeglass. For Ollama, install a local model and start Ollama. Timeglass never switches services by itself and never buys credits. Never put keys in a recording.</p>
  </section>;
}

const snippet = `import httpx
from timeglass.sdk import CaptureMiddleware, Recorder, RecordingTransport
from timeglass.policy import CapturePolicy

recorder = Recorder(CapturePolicy(
    secret_fields=["ssn"],
    json_paths=["customer.email"],
))
app.add_middleware(CaptureMiddleware, recorder=recorder)

# Inject this transport into the application's HTTPX clients.
transport = RecordingTransport(recorder, httpx.AsyncHTTPTransport())

# Optional deterministic inputs in application code:
from timeglass.controls import controlled_now, controlled_uuid`;

export function SetupView() {
  return <section className="page"><h1>How Timeglass works</h1>
    <p className="lede">A bug report is usually a long list of things that happened. Timeglass finds the few that matter and turns them into a test.</p>
    <ol className="getting-started">
      <li><h2>Record</h2><p>Pick a sample, or open a recording file. Every request, reply and outside call is saved on this computer.</p></li>
      <li><h2>Narrow</h2><p>“Find the steps that matter” runs the app again and again, leaving steps out. If the bug still happens, those steps were not needed.</p></li>
      <li><h2>Prove</h2><p>“Check the fix” runs the remaining steps against the broken and the fixed version. “Prepare a test” packs them into a file your developer can run.</p></li>
    </ol>
    <Notice>Timeglass checks a fix that your developer supplies. It does not edit your app. Each sample already includes a fixed version.</Notice>
    <h2>Opening someone else’s recording</h2>
    <p className="muted">Anyone can open and read a recording. Running checks on it needs the matching app, which a developer must connect and trust first.</p>
    <details className="details"><summary>For developers: connect your own app</summary>
      <p className="muted">Supported Python ASGI apps need the capture middleware, an HTTPX recording transport and an explicitly trusted fixture adapter that resets test data. Opening a recording never installs or trusts code.</p>
      <pre className="code-block"><code>{snippet}</code></pre><h3>Upload a recording</h3>
      <Code value={{ start: 'POST /api/v1/captures', events: 'POST /api/v1/captures/{id}/events', finalize: 'POST /api/v1/captures/{id}/complete' }} />
      <p className="muted">Only sequential JSON requests and configured time or UUID hooks are recorded. Missing data stays visible.</p>
      {!demo && <a className="button" href="/docs" target="_blank" rel="noreferrer">Open the API reference</a>}
    </details>
  </section>;
}
