/** Turns recorded jobs into what the hourglass shows. Pure: no React, no network, nothing invented. */
import type { Capsule, Check, Comparison, Job, Reduction, ReplayResult, VerifiedExport } from './types';

export type StoryState = 'recorded' | 'shrinking' | 'shrunk' | 'proven' | 'unconfirmed';
export interface Story {
  state: StoryState;
  running?: Job;
  /** The latest usable reduction. Comparison and export only count when they belong to it. */
  reductionJob?: Job;
  reduction?: Reduction;
  /** The newest reduction attempt, when it ended without a usable result. An older usable one may still be shown. */
  failedAttempt?: Job;
  trail: Check[];
  limited: boolean;
  reproduced: boolean;
  comparison?: Comparison;
  verifiedExport?: Job;
}
export interface Row { check: number | null; indexes: number[]; skipped: number }
export interface Block { indexes: number[]; failing: boolean }
export type Next = 'replay' | 'minimize' | 'compare' | 'export' | 'download';

const MAX_ROWS = 6;
const isActive = (job: Job) => job.state === 'queued' || job.state === 'running';
const range = (length: number) => Array.from({ length }, (_, index) => index);
export const expand = (ranges: [number, number][]) => ranges.flatMap(([from, to]) => range(to - from + 1).map(offset => from + offset));

/** Jobs arrive newest first. */
export function storyOf(jobs: Job[]): Story {
  const running = jobs.find(isActive);
  const attempts = jobs.filter(job => job.kind === 'minimize');
  const usable = attempts.find(job => job.state === 'succeeded' && !['unstable_baseline', 'validation_failed'].includes((job.result as Reduction).reason));
  const reduction = usable?.result as Reduction | undefined;
  const mine = (job: Job) => job.state === 'succeeded' && !!usable && (job.result as Comparison | VerifiedExport).source_job === usable.id;
  const comparison = jobs.find(job => job.kind === 'compare' && mine(job))?.result as Comparison | undefined;
  const verifiedExport = jobs.find(job => job.kind === 'verify_export' && mine(job));
  const reproduced = jobs.some(job => job.kind === 'replay' && job.state === 'succeeded' && (job.result as ReplayResult).outcome === 'same_failure');
  const shrinking = running?.kind === 'minimize';
  const failedAttempt = attempts[0] && attempts[0] !== usable && !isActive(attempts[0]) ? attempts[0] : undefined;
  const shown = shrinking ? running : usable ?? failedAttempt;
  const saved = (shown?.result as Reduction | null)?.trail ?? shown?.progress.trail ?? [];
  // A search resumed from 0.1.0 progress has only the end of its history, which would draw a wrong start.
  const trail = saved[0]?.stage === 'baseline' ? saved : [];
  return {
    // A search only starts leaving steps out once the full recording has failed the same way repeatedly.
    running, reproduced: reproduced || trail.some(check => check.stage !== 'baseline'), comparison, verifiedExport, failedAttempt, reductionJob: usable, reduction, trail,
    limited: reduction?.reason === 'budget_exhausted',
    state: shrinking ? 'shrinking' : !usable ? failedAttempt ? 'unconfirmed' : 'recorded' : proves(comparison) && verifiedExport ? 'proven' : 'shrunk',
  };
}

export const proves = (comparison?: Comparison) => comparison?.broken.outcome === 'same_failure' && comparison.fixed.outcome === 'passed';

export function nextStep(capsule: Capsule, story: Story): Next | null {
  if (!capsule.complete) return null;
  if (!story.reduction) return story.reproduced ? 'minimize' : 'replay';
  if (!proves(story.comparison)) return 'compare';
  return story.verifiedExport ? 'download' : 'export';
}

const shrinks = (check: Check) => check.stage === 'requests' && check.outcome === 'same_failure';

/** One row for the recording, then one for each time it got shorter, up to a position in the history. */
export function rowsAt(source: { trail?: Check[]; capsule?: Capsule }, original: Capsule, position: number): Row[] {
  const first: Row = { check: null, indexes: range(original.actions.length), skipped: 0 };
  if (!source.trail?.length) {
    // Results saved before 0.2.0 have no history, only an ending.
    if (!source.capsule) return [first];
    const kept = new Set(source.capsule.actions.map(action => action.id));
    return [first, { check: null, indexes: first.indexes.filter(index => kept.has(original.actions[index].id)), skipped: 0 }];
  }
  const rows = source.trail.slice(0, position + 1).filter(shrinks).map(check => ({ check: check.number, indexes: expand(check.steps), skipped: 0 }));
  const room = MAX_ROWS - 1;
  if (rows.length <= room) return [first, ...rows];
  const tail = rows.slice(-(room - 1));
  tail[0] = { ...tail[0], skipped: rows.length - room };
  return [first, rows[0], ...tail];
}

/** Fits steps into `capacity` blocks, or three when the failing step, always on its own, has steps on both sides. */
export function groupSteps(capsule: Capsule, indexes: number[], capacity: number): Block[] {
  const failing = capsule.actions.findIndex(action => action.id === capsule.predicate.action_id);
  const single = indexes.map(index => ({ indexes: [index], failing: index === failing }));
  if (single.length <= capacity) return single;
  const route = (index: number) => `${capsule.actions[index].request.method} ${capsule.actions[index].request.path.split('?')[0]}`;
  const merged: Block[] = [];
  for (const block of single) {
    const last = merged.at(-1);
    if (last && !last.failing && !block.failing && route(last.indexes[0]) === route(block.indexes[0])) last.indexes.push(block.indexes[0]);
    else merged.push({ ...block, indexes: [...block.indexes] });
  }
  if (merged.length <= capacity) return merged;
  const at = merged.findIndex(block => block.failing);
  const before = at < 0 ? merged : merged.slice(0, at);
  const after = at < 0 ? [] : merged.slice(at + 1);
  const slots = Math.max(before.length && after.length ? 2 : 1, capacity - (at < 0 ? 0 : 1));
  const forAfter = !after.length ? 0 : !before.length ? slots : Math.min(slots - 1, Math.max(1, Math.round(slots * after.length / (before.length + after.length))));
  return [...bundle(before, slots - forAfter), ...(at < 0 ? [] : [merged[at]]), ...bundle(after, forAfter)];
}

function bundle(blocks: Block[], count: number): Block[] {
  if (blocks.length <= count) return blocks;
  return range(count).map(slot => ({
    failing: false,
    indexes: blocks.slice(Math.floor(slot * blocks.length / count), Math.floor((slot + 1) * blocks.length / count)).flatMap(block => block.indexes),
  }));
}

/** "step 7", "steps 1 to 4", "steps 5 and 6", "steps 1 to 3 and 9" */
export function nameSteps(indexes: number[]): string {
  const runs: [number, number][] = [];
  for (const index of indexes) {
    const last = runs.at(-1);
    if (last && last[1] === index - 1) last[1] = index;
    else runs.push([index, index]);
  }
  const parts = runs.flatMap(([from, to]) => from === to ? [`${from + 1}`] : to - from === 1 ? [`${from + 1}`, `${to + 1}`] : [`${from + 1} to ${to + 1}`]);
  if (parts.length > 4) return `${indexes.length} steps`;
  const list = parts.length === 1 ? parts[0] : `${parts.slice(0, -1).join(', ')} and ${parts.at(-1)}`;
  return `step${indexes.length === 1 ? '' : 's'} ${list}`;
}

export function explainCheck(source: { trail?: Check[] }, total: number, position: number): string {
  const trail = source.trail ?? [];
  const check = trail[position];
  if (!check) return '';
  const steps = expand(check.steps);
  const earlier = trail.slice(0, position).filter(item => item.outcome === 'same_failure').at(-1);
  const before = earlier ? expand(earlier.steps) : range(total);
  const happened = check.outcome === 'same_failure';
  const instead = check.outcome === 'passed' ? 'the bug disappears' : check.outcome === 'different_failure' ? 'a different problem appears' : 'the check cannot confirm the bug';
  if (check.stage === 'requests') {
    const kept = new Set(steps);
    const removed = before.filter(index => !kept.has(index));
    const one = removed.length === 1;
    return `Without ${nameSteps(removed)}, ${happened ? 'the bug still happens' : instead}. ${one ? 'It' : 'They'} ${happened ? one ? 'is removed' : 'are removed' : one ? 'stays' : 'stay for now'}.`;
  }
  if (check.stage === 'payload') return `Sending less information (${earlier?.bytes ?? check.bytes} to ${check.bytes} B), ${happened ? 'the bug still happens. The smaller version is used' : `${instead}. The information stays`}.`;
  const subject = check.stage === 'final' ? `The ${steps.length} remaining steps` : `All ${steps.length} steps`;
  return happened ? `${subject} cause the bug again.` : `${subject} were run again, but ${instead}.`;
}

const fields = (body: unknown) => body !== null && typeof body === 'object' ? Object.keys(body).sort().join() : typeof body;

/** Generated times and IDs may differ, so only status, set of fields and outside calls count as a split. */
export function firstSplit(capsule: Capsule, broken: ReplayResult, fixed: ReplayResult): string {
  const shape = (run: ReplayResult, id: string) => {
    const response = run.responses[id];
    return response ? `${response.status}|${fields(response.body)}|${run.used?.[id]?.length ?? 0}` : 'no response';
  };
  return capsule.actions.find(action => shape(broken, action.id) !== shape(fixed, action.id))?.id ?? capsule.predicate.action_id;
}

export interface TimeMap {
  timed: boolean; start: number; end: number;
  steps: { id: string; at: number; duration: number }[];
  services: { host: string; calls: { id: string; scope: string; error: string | null }[] }[];
}

/** Service replies have no recorded timing, so callers may only place them under the step that made them. */
export function lanes(capsule: Capsule): TimeMap {
  const timed = capsule.actions.every(action => action.elapsed_ms != null && action.duration_ms != null);
  const steps = capsule.actions.map((action, index) => ({ id: action.id, at: timed ? action.elapsed_ms! : index, duration: timed ? action.duration_ms! : 0.6 }));
  const services = new Map<string, TimeMap['services'][number]>();
  for (const item of capsule.dependencies) {
    let host = item.url;
    try { host = new URL(item.url).host; } catch { /* Keep the recorded text. */ }
    if (!services.has(host)) services.set(host, { host, calls: [] });
    services.get(host)!.calls.push({ id: item.id, scope: item.scope, error: item.error });
  }
  return { timed, steps, services: [...services.values()], start: Math.min(...steps.map(step => step.at)), end: Math.max(...steps.map(step => step.at + step.duration)) };
}
