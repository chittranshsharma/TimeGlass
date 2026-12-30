import { useEffect, useRef, useState, type ChangeEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import * as Tabs from '@radix-ui/react-tabs';
import { ArrowDownToLine, CheckCircle2, Ellipsis, FolderOpen, LoaderCircle, Plus, Search } from 'lucide-react';
import { api, demo, fileUrl } from './api';
import { Compare } from './Compare';
import { Evidence } from './Evidence';
import { Hourglass } from './Hourglass';
import { date, exampleNames, friendlyError, isSample, jobNames, nextLabels, outcomeLabels, samples, searchEnded, storyLine } from './language';
import { AIView, HistoryView, Samples, SettingsView, SetupView } from './panels';
import { nextStep, rowsAt, storyOf } from './story';
import { TimeMap } from './TimeMap';
import { active, type Capsule, type CapsuleSummary, type Job, type ReplayResult, type SystemStatus } from './types';
import { ErrorMessage, Menu, Notice } from './ui';

type Navigation = { capsule: string; event: string; view: string; section: string };
type Run = { kind: 'replays' | 'minimizations' | 'comparisons' | 'export-checks'; fixed?: boolean; budget?: number };
const readNavigation = (): Navigation => {
  const params = new URLSearchParams(window.location.hash.slice(1));
  return { capsule: params.get('capsule') ?? '', event: params.get('event') ?? '', view: params.get('view') ?? '', section: params.get('section') ?? 'investigations' };
};

function useNavigation() {
  const [navigation, setNavigation] = useState(readNavigation);
  useEffect(() => { const listener = () => setNavigation(readNavigation()); window.addEventListener('hashchange', listener); return () => window.removeEventListener('hashchange', listener); }, []);
  const navigate = (patch: Partial<Navigation>) => {
    const params = new URLSearchParams();
    Object.entries({ ...readNavigation(), ...patch }).forEach(([key, value]) => { if (value) params.set(key, value); });
    // Moving between steps should not fill the Back button's history.
    if (Object.keys(patch).length === 1 && 'event' in patch) window.location.replace(`#${params}`);
    else window.location.hash = params.toString();
  };
  return [navigation, navigate] as const;
}

/** Refreshes on every worker event. Polling covers a lost connection. */
function useProgress(job: Job | undefined, capsuleId: string) {
  const client = useQueryClient();
  const [reconnecting, setReconnecting] = useState(false);
  const jobId = job?.id ?? '';
  useEffect(() => {
    if (!jobId || demo) return;
    const refresh = () => void client.invalidateQueries({ queryKey: ['jobs', capsuleId] });
    const stream = new EventSource(fileUrl(`/jobs/${jobId}/events`));
    stream.onopen = () => setReconnecting(false);
    stream.onmessage = refresh;
    stream.onerror = () => setReconnecting(true);
    stream.addEventListener('complete', () => { stream.close(); refresh(); });
    return () => { stream.close(); setReconnecting(false); void client.invalidateQueries({ queryKey: ['capsules'] }); };
  }, [jobId, capsuleId, client]);
  return reconnecting;
}

const progressOf = (item: CapsuleSummary) => item.reduced_actions == null ? `${item.actions} ${item.actions === 1 ? 'step' : 'steps'}` : `${item.actions} to ${item.reduced_actions}${item.proven ? ', proven' : ''}`;

function Recordings({ current, onOpen, onRecord, onUpload, busy }: { current: string; onOpen: (id: string) => void; onRecord: (defect: string) => void; onUpload: (event: ChangeEvent<HTMLInputElement>) => void; busy: boolean }) {
  const none = { project: '', revision: '', complete: '', outcome: '', recorded_after: '' };
  const [search, setSearch] = useState('');
  const [settled, setSettled] = useState('');
  const [filters, setFilters] = useState(none);
  const [page, setPage] = useState(0);
  const file = useRef<HTMLInputElement>(null);
  useEffect(() => { const timer = window.setTimeout(() => { setSettled(search); setPage(0); }, 200); return () => window.clearTimeout(timer); }, [search]);
  const change = (key: keyof typeof none, value: string) => { setFilters(previous => ({ ...previous, [key]: value })); setPage(0); };
  const params = new URLSearchParams({ limit: '100', offset: String(page * 100), q: settled });
  Object.entries(filters).forEach(([key, value]) => { if (value) params.set(key, key === 'recorded_after' ? new Date(value).toISOString() : value); });
  const list = useQuery({ queryKey: ['capsules', params.toString()], queryFn: () => api<CapsuleSummary[]>(`/capsules?${params}`) });
  const filtering = !!settled || Object.values(filters).some(Boolean);
  return <aside className="recordings" aria-label="Recordings">
    {!demo && <><label className="search"><Search size={16} aria-hidden="true" /><input aria-label="Search recordings" placeholder="Search recordings" value={search} onChange={event => setSearch(event.target.value)} /></label>
    <details className="filters"><summary>Filter{Object.values(filters).some(Boolean) ? ' (on)' : ''}</summary>
      <label>App name<input value={filters.project} onChange={event => change('project', event.target.value)} /></label>
      <label>App version<input value={filters.revision} onChange={event => change('revision', event.target.value)} /></label>
      <label>Recording<select value={filters.complete} onChange={event => change('complete', event.target.value)}><option value="">Any</option><option value="true">Ready for checks</option><option value="false">Some steps missing</option></select></label>
      <label>Checks<select value={filters.outcome} onChange={event => change('outcome', event.target.value)}><option value="">Any result</option><option value="same_failure">Bug happened again</option><option value="passed">Bug did not happen</option><option value="untried">Not tested yet</option></select></label>
      <label>Recorded after<input type="date" value={filters.recorded_after} onChange={event => change('recorded_after', event.target.value)} /></label>
      <button className="button" onClick={() => { setFilters(none); setSearch(''); setPage(0); }}>Clear filters</button>
    </details></>}
    <ErrorMessage error={list.error} />
    <ul className="recording-list">{list.data?.map(item => <li key={item.id}><button className={item.id === current ? 'current' : ''} aria-current={item.id === current ? 'page' : undefined} onClick={() => onOpen(item.id)}>
      <strong>{isSample(item) ? exampleNames[item.fixture!] : item.project}</strong>
      <span className="recording-meta"><span className={item.proven ? 'proven' : ''}>{item.proven && <CheckCircle2 size={14} aria-hidden="true" />}{progressOf(item)}</span><time dateTime={item.created_at}>{date(item.created_at)}</time></span>
    </button></li>)}</ul>
    {list.data?.length === 0 && filtering && <p className="muted small">No recordings match.</p>}
    {(page > 0 || list.data?.length === 100) && <div className="button-row"><button className="button" disabled={page === 0} onClick={() => setPage(page - 1)}>Newer</button><button className="button" disabled={list.data?.length !== 100} onClick={() => setPage(page + 1)}>Older</button></div>}
    {demo ? <p className="muted small demo-note">Recording and opening files need the installed app.</p> : <div className="recording-actions">
      <Menu className="button" disabled={busy} trigger={<><Plus size={16} aria-hidden="true" />Record a sample</>}>{samples.map(sample => <button key={sample.defect} onClick={() => onRecord(sample.defect)}>{exampleNames[sample.fixture]}</button>)}</Menu>
      <button className="button" disabled={busy} onClick={() => file.current?.click()}><FolderOpen size={16} aria-hidden="true" />Open a file</button>
      <input ref={file} type="file" accept="application/json,.json" hidden onChange={onUpload} />
    </div>}
  </aside>;
}

function Investigation({ capsule, jobs, status, view, event, navigate, onError }: { capsule: Capsule; jobs: Job[]; status?: SystemStatus; view: string; event: string; navigate: (patch: Partial<Navigation>) => void; onError: (error: unknown) => void }) {
  const client = useQueryClient();
  const [technical, setTechnical] = useState(() => { try { return localStorage.getItem('timeglass.developerView') === 'true'; } catch { return false; } });
  const [place, setPlace] = useState('auto');
  const [budget, setBudget] = useState(100);
  const details = useRef<HTMLDivElement>(null);
  const story = storyOf(jobs);
  const { running, reduction, reductionJob, verifiedExport, failedAttempt } = story;
  const reconnecting = useProgress(running, capsule.id);
  const execution = place === 'auto' ? status?.runner_ready && capsule.fixture in exampleNames ? 'docker' : 'native' : place;
  const queued = () => { onError(null); void client.invalidateQueries({ queryKey: ['jobs', capsule.id] }); };
  const run = useMutation({
    mutationFn: ({ kind, fixed = false, budget: limit = budget }: Run) => api(`/capsules/${capsule.id}/${kind}`, kind === 'export-checks' ? { source_job: reductionJob?.id } : kind === 'comparisons' ? { source_job: reductionJob?.id, execution } : { execution, budget: limit, fixed, simplify_payloads: true }),
    onSuccess: queued, onError,
  });
  const cancel = useMutation({ mutationFn: () => api(`/jobs/${running!.id}/cancel`, {}), onSuccess: queued, onError });
  const save = useMutation({ mutationFn: () => api<{ id: string }>(`/jobs/${reductionJob!.id}/save-capsule`, {}), onSuccess: value => { void client.invalidateQueries({ queryKey: ['capsules'] }); navigate({ capsule: value.id, event: '' }); }, onError });
  const busy = !!running || run.isPending || !status;
  const selected = capsule.actions.find(action => action.id === event) ?? capsule.actions.find(action => action.id === capsule.predicate.action_id) ?? capsule.actions[0];
  const replay = jobs.find(job => job.kind === 'replay' && job.state === 'succeeded')?.result as ReplayResult | undefined;
  const tab = ['compare', 'ai', 'history'].includes(view) ? view : 'timeline';
  const next = nextStep(capsule, story);
  const latest = jobs[0];
  const start: Record<'replay' | 'minimize' | 'compare' | 'export', Run> = { replay: { kind: 'replays' }, minimize: { kind: 'minimizations' }, compare: { kind: 'comparisons' }, export: { kind: 'export-checks' } };
  const open = (id: string) => { navigate({ capsule: capsule.id, event: id, view: 'timeline' }); details.current?.scrollIntoView({ block: 'nearest', behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }); };
  const sample = isSample(capsule);
  const checks = running?.kind === 'minimize' ? running.progress.attempts : undefined;
  const left = story.trail.length > 0 && rowsAt(story, capsule, story.trail.length).at(-1)!.indexes.length;
  return <>
    <header className="investigation-header">
      <div><h1>{sample ? exampleNames[capsule.fixture] : `Recorded problem in ${capsule.project}`}</h1>
        <p className="muted">{sample ? 'Sample app' : `${capsule.project}, version ${capsule.revision}`}, recorded {date(capsule.captured_at)}</p></div>
      <div className="button-row">
        {next === 'download' ? <a className="button primary" href={fileUrl(`/jobs/${verifiedExport!.id}/export`)} download><ArrowDownToLine size={17} aria-hidden="true" />{nextLabels.download}</a>
          : next && <button className="button primary" disabled={busy} onClick={() => run.mutate(start[next])}>{nextLabels[next]}</button>}
        <Menu className="button square" label="More actions" trigger={<Ellipsis size={18} aria-hidden="true" />}>
          <button disabled={busy || !capsule.complete} onClick={() => run.mutate({ kind: 'replays' })}>Run the full recording</button>
          <button disabled={busy || !capsule.complete} onClick={() => run.mutate({ kind: 'replays', fixed: true })}>Run the full recording with the fix</button>
          <button disabled={busy || !capsule.complete} onClick={() => run.mutate({ kind: 'minimizations' })}>{reduction ? 'Find the steps again' : 'Find the steps that matter'}</button>
          {reduction && <button disabled={busy} onClick={() => run.mutate({ kind: 'comparisons' })}>Check the fix</button>}
          {reduction && !demo && <button disabled={save.isPending} onClick={() => save.mutate()}>Open the shorter recording</button>}
          <a href={fileUrl(`/capsules/${capsule.id}/export`)} download>Download a test of all steps</a>
          <a href={fileUrl(`/capsules/${capsule.id}/download`)} download>Save the recording (.json)</a>
        </Menu>
      </div>
    </header>
    <div className="story-line" role="status">
      {running ? <><LoaderCircle size={18} className="spin" aria-hidden="true" /><p>{running.cancel_requested ? 'Stopping…' : `${jobNames[running.kind]}: ${running.state === 'queued' ? 'waiting for the worker' : checks ? `check ${checks}${left ? `, ${left} steps left` : ''}` : 'running'}`}{reconnecting && '. Reconnecting; the check is still saved'}{demo && <span className="muted"> (took {demo.seconds(running)} s)</span>}</p>{demo ? <><button className="button" onClick={demo.faster}>Faster</button><button className="button" onClick={demo.skip}>Skip</button></> : <button className="button" onClick={() => cancel.mutate()} disabled={running.cancel_requested}>Cancel</button>}</>
        : <p>{storyLine(capsule, story)}</p>}
    </div>
    {capsule.limitations.length > 0 && <Notice>{capsule.limitations.join('. ')}</Notice>}
    {latest?.state === 'failed' && <Notice tone="danger">{jobNames[latest.kind]} could not finish: {friendlyError(latest.error)}</Notice>}
    {!reduction && !running && replay && replay.outcome !== 'same_failure' && <Notice>{outcomeLabels[replay.outcome]}.</Notice>}
    {reduction && failedAttempt && !running && failedAttempt.state !== 'failed' && <Notice>The latest search changed nothing. {searchEnded(failedAttempt)} The earlier result is still shown.</Notice>}
    {story.limited && !running && <Notice action={<button className="button" disabled={busy} onClick={() => run.mutate({ kind: 'minimizations', budget: Math.min(1000, Math.max(100, reduction!.attempts * 2)) })}>Try a higher limit</button>}>Check limit reached. These steps do cause the bug, but a shorter example may exist.</Notice>}
    <Hourglass capsule={capsule} story={story} selected={selected.id} technical={technical} autoPlay={demo?.opening(capsule.id)} onSelect={open} />
    <div ref={details} className="details-area">
      <Tabs.Root value={tab} onValueChange={value => navigate({ capsule: capsule.id, view: value })}>
        <div className="tab-row"><Tabs.List aria-label="Details"><Tabs.Trigger value="timeline">Time map</Tabs.Trigger><Tabs.Trigger value="compare">Compare</Tabs.Trigger><Tabs.Trigger value="ai">AI explanation</Tabs.Trigger><Tabs.Trigger value="history">History</Tabs.Trigger></Tabs.List>
          <label className="developer-toggle"><input type="checkbox" checked={technical} onChange={change => { setTechnical(change.target.checked); try { localStorage.setItem('timeglass.developerView', String(change.target.checked)); } catch { /* Keep the choice for this session. */ } }} />Developer view</label></div>
        {technical && <div className="developer-options">
          {!demo && <><label>Run checks<select value={execution} disabled={busy} onChange={change => setPlace(change.target.value)}><option value="native">On this computer</option><option value="docker" disabled={!status?.runner_ready || !(capsule.fixture in exampleNames)}>In Docker{status?.runner_ready ? '' : ' (not available)'}</option></select></label>
          <label>Most checks per search<input type="number" min={6} max={1000} defaultValue={budget} disabled={busy} onBlur={change => { const value = Math.min(1000, Math.max(6, Number(change.target.value) || 100)); change.target.value = String(value); setBudget(value); }} /></label></>}
          <p className="muted small">{capsule.dependencies.length} saved service replies, {capsule.controlled_values.length || 'no'} controlled time or ID values. Recording {capsule.id.slice(0, 8)}, revision {capsule.revision}.</p>
        </div>}
        <Tabs.Content value="timeline"><TimeMap capsule={capsule} selected={selected.id} onSelect={id => navigate({ event: id })} /><Evidence key={selected.id} technical={technical} capsule={capsule} action={selected} replay={replay} /></Tabs.Content>
        <Tabs.Content value="compare"><Compare story={story} technical={technical} /></Tabs.Content>
        <Tabs.Content value="ai"><AIView capsule={capsule} jobs={jobs} onQueued={queued} onReference={open} onError={onError} /></Tabs.Content>
        <Tabs.Content value="history"><HistoryView jobs={jobs} /></Tabs.Content>
      </Tabs.Root>
    </div>
  </>;
}

export function App() {
  const client = useQueryClient();
  const [navigation, navigate] = useNavigation();
  const [error, setError] = useState<unknown>(null);
  const status = useQuery({ queryKey: ['status'], queryFn: () => api<SystemStatus>('/status'), staleTime: 30000, refetchInterval: 60000 });
  const newest = useQuery({ queryKey: ['capsules', 'newest'], queryFn: () => api<CapsuleSummary[]>('/capsules?limit=1') });
  const capsuleId = navigation.capsule || newest.data?.[0]?.id || '';
  const capsule = useQuery({ queryKey: ['capsule', capsuleId], queryFn: () => api<Capsule>(`/capsules/${capsuleId}`), enabled: !!capsuleId });
  const jobs = useQuery({ queryKey: ['jobs', capsuleId], queryFn: () => api<Job[]>(`/capsules/${capsuleId}/jobs`), enabled: !!capsuleId, refetchInterval: query => query.state.data?.some(active) ? demo ? 200 : 1000 : false });
  const opened = (value: { id: string }) => { setError(null); void client.invalidateQueries({ queryKey: ['capsules'] }); navigate({ capsule: value.id, event: '', section: '', view: '' }); };
  const record = useMutation({ mutationFn: (defect: string) => api<{ id: string }>(`/demo/capture?defect=${defect}`, {}), onSuccess: opened, onError: setError });
  const load = useMutation({ mutationFn: (data: unknown) => api<{ id: string }>('/capsules', data), onSuccess: opened, onError: setError });
  async function upload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    if (file.size > 8 * 1024 * 1024) { setError(new Error('This recording is larger than the 8 MB limit.')); return; }
    try { load.mutate(JSON.parse(await file.text())); } catch { setError(new Error('This file could not be read. Choose a Timeglass recording (.json).')); }
  }
  const section = ['settings', 'setup'].includes(navigation.section) ? navigation.section : 'investigations';
  const link = (name: string, label: string) => <a href={`#section=${name}`} aria-current={section === name ? 'page' : undefined} onClick={event => { event.preventDefault(); navigate({ section: name }); }}>{label}</a>;
  const failure = error || status.error;
  return <><a className="skip-link" href="#main" onClick={event => { event.preventDefault(); document.getElementById('main')?.focus(); }}>Skip to the recording</a>
    <header className="topbar">
      <a className="brand" href="#section=investigations"><svg width="22" height="24" viewBox="0 0 22 24" aria-hidden="true"><path d="M2 2h18M2 22h18M4 2c0 6 5 7 5 10s-5 4-5 10M18 2c0 6-5 7-5 10s5 4 5 10" /></svg>timeglass</a>
      <nav aria-label="Main">{link('investigations', 'Recordings')}{link('setup', 'How it works')}{link('settings', 'Settings')}</nav>
      <p className="where">{demo ? 'Recorded demo' : status.isError ? 'Not connected' : !status.data ? 'Connecting' : status.data.runner_ready ? 'Checks can run in Docker' : 'Checks run on this computer'}</p>
    </header>
    {demo && <aside className="demo-banner" aria-label="About this demo"><p><strong>Recorded run. Nothing is executing here.</strong> <a href={demo.HOME}>Install Timeglass</a> to run it yourself.</p><p className="muted small">Recorded {date(demo.recorded.recorded_at)} with version {demo.recorded.version}</p>
      {capsuleId && section === 'investigations' && <button className="button" onClick={() => { demo!.restart(capsuleId); void client.invalidateQueries(); }}>Start from the beginning</button>}</aside>}
    <main id="main" tabIndex={-1}>
      {!!failure && <div className="banner"><ErrorMessage error={failure} onDismiss={error ? () => setError(null) : undefined} /></div>}
      {section === 'settings' ? demo ? <section className="page"><h1>Settings</h1><p className="muted">This demo has no settings, storage or AI connections. They are part of the installed app.</p></section> : <SettingsView status={status.data} /> : section === 'setup' ? <SetupView /> : newest.data && !capsuleId ? <Samples busy={record.isPending ? record.variables : null} onRecord={defect => record.mutate(defect)} /> : <div className="layout">
        <Recordings current={capsuleId} busy={record.isPending || load.isPending} onOpen={id => navigate({ capsule: id, event: '', view: '' })} onRecord={defect => record.mutate(defect)} onUpload={event => void upload(event)} />
        <div className="investigation"><ErrorMessage error={capsule.error || jobs.error || newest.error} />
          {capsule.data && jobs.data ? <Investigation key={capsuleId} capsule={capsule.data} jobs={jobs.data} status={status.data} view={navigation.view} event={navigation.event} navigate={navigate} onError={setError} />
            : (capsule.isLoading || jobs.isLoading) && <p className="muted loading"><LoaderCircle className="spin" size={18} aria-hidden="true" />Opening the recording</p>}
        </div>
      </div>}
    </main>
  </>;
}
