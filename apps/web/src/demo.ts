/** Plays back jobs that really ran. scripts/record_demo.py writes the files; nothing here invents a result. */
import { exampleNames } from './language';
import { proves } from './story';
import type { Capsule, CapsuleSummary, Check, Comparison, Job, Reduction } from './types';

interface Sample { defect: string; capsule: Capsule; jobs: Job[] }
interface Recorded { version: string; recorded_at: string; samples: Sample[] }
interface Playing { job: Job; elapsed: number; last: number }

export const HOME = 'https://github.com/chittranshsharma/TimeGlass';
export const recorded = await fetch('./data.json').then(response => response.json()) as Recorded;

const finished = new Map(recorded.samples.map(sample => [sample.capsule.id, order(sample.jobs)]));
let playing: Playing | null = null;
let speed = 1;
let opened = '';

function order(jobs: Job[]) {
  const story: Job['kind'][] = ['verify_export', 'compare', 'minimize', 'replay'];
  return jobs.filter(job => job.kind !== 'replay' || (job.result as { outcome: string }).outcome === 'same_failure').sort((a, b) => story.indexOf(a.kind) - story.indexOf(b.kind));
}
const sampleOf = (capsuleId: string) => {
  const sample = recorded.samples.find(item => item.capsule.id === capsuleId);
  if (!sample) throw new Error('This demo only contains its three recorded samples.');
  return sample;
};
const wall = (job: Job) => Date.parse(job.finished_at!) - Date.parse(job.created_at);
export const seconds = (job: Job) => {
  const source = playing?.job.id === job.id ? playing.job : job;
  return (wall(source) / 1000).toFixed(1);
};

function advance() {
  if (!playing) return;
  const now = performance.now();
  playing.elapsed += (now - playing.last) * speed;
  playing.last = now;
  if (playing.elapsed < wall(playing.job)) return;
  finished.get(playing.job.capsule_id)!.unshift(playing.job);
  playing = null;
}
function visible({ job, elapsed }: Playing): Job {
  const trail: Check[] = [];
  let spent = 0;
  for (const check of (job.result as Partial<Reduction>).trail ?? []) { spent += check.ms; if (spent <= elapsed) trail.push(check); }
  return { ...job, state: 'running', result: null, finished_at: null, progress: job.kind === 'minimize' ? { attempts: trail.length + 1, trail } : {} };
}
function jobsOf(capsuleId: string) {
  advance();
  const done = finished.get(sampleOf(capsuleId).capsule.id)!;
  return playing?.job.capsule_id === capsuleId ? [visible(playing), ...done] : [...done];
}
function summary({ capsule }: Sample): CapsuleSummary {
  const done = finished.get(capsule.id)!;
  const reduction = done.find(job => job.kind === 'minimize')?.result as Reduction | undefined;
  return {
    id: capsule.id, project: capsule.project, revision: capsule.revision, actions: capsule.actions.length, created_at: capsule.captured_at, fixture: capsule.fixture, complete: capsule.complete,
    reduced_actions: reduction?.reduced_actions ?? null,
    proven: proves(done.find(job => job.kind === 'compare')?.result as Comparison | undefined) && done.some(job => job.kind === 'verify_export'),
  };
}
function start(capsuleId: string, path: string, data: { fixed?: boolean }) {
  advance();
  if (playing) throw new Error('Another recorded check is still playing. Let it finish or skip it.');
  const kind = ({ replays: 'replay', minimizations: 'minimize', comparisons: 'compare', 'export-checks': 'verify_export' } as Record<string, Job['kind']>)[path];
  const job = sampleOf(capsuleId).jobs.find(item => item.kind === kind && (kind !== 'replay' || ((item.result as { outcome: string }).outcome === 'passed') === !!data.fixed));
  if (!job) throw new Error('This check was not recorded for the demo. Install Timeglass to run it.');
  // Later proof belongs to the earlier search, so starting a search again clears it.
  const cleared = kind === 'minimize' ? ['minimize', 'compare', 'verify_export'] : kind === 'replay' ? [] : [kind];
  finished.set(capsuleId, finished.get(capsuleId)!.filter(item => item.id !== job.id && !cleared.includes(item.kind)));
  speed = 1;
  playing = { job, elapsed: 0, last: performance.now() };
  return { job_id: job.id };
}

export const faster = () => { advance(); speed *= 4; };
export const skip = () => { if (playing) playing.elapsed = Infinity; };
export const restart = (capsuleId: string) => { if (playing?.job.capsule_id === capsuleId) playing = null; finished.set(capsuleId, []); opened = 'none'; };
/** The first recording a visitor sees plays its search once. */
export const opening = (capsuleId: string) => (opened ||= capsuleId) === capsuleId;

export function file(path: string): string {
  const [, kind, id, name] = path.split('/');
  const sample = recorded.samples.find(item => kind === 'jobs' ? item.jobs.some(job => job.id === id) : item.capsule.id === id);
  if (!sample) return '#';
  return `./files/${sample.defect}${kind === 'jobs' ? '-test.zip' : name === 'export' ? '-all-steps.zip' : '.json'}`;
}

export async function answer(path: string, data?: unknown): Promise<unknown> {
  const [, resource, id, action] = path.split('?')[0].split('/');
  if (data === undefined && resource === 'status') return { version: recorded.version, database: true, fixtures: Object.keys(exampleNames) };
  if (data === undefined && resource === 'capsules') return !id ? recorded.samples.map(summary) : action === 'jobs' ? jobsOf(id) : sampleOf(id).capsule;
  if (resource === 'capsules' && id && action) return start(id, action, data as { fixed?: boolean });
  throw new Error('This is part of the installed app, not of this recorded demo.');
}
