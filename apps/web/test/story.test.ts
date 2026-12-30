import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { explainCheck, firstSplit, groupSteps, lanes, nextStep, rowsAt, storyOf } from '../src/story.ts';
import type { Capsule, Job, Reduction, ReplayResult } from '../src/types.ts';

type Sample = { capsule: Capsule; reduction: Reduction; broken: ReplayResult; fixed: ReplayResult };
const samples = JSON.parse(readFileSync(new URL('./fixtures/samples.json', import.meta.url), 'utf8')) as Record<'duplicate' | 'timeout' | 'inventory', Sample>;
const { capsule, reduction, broken, fixed } = samples.duplicate;
const job = (id: string, kind: Job['kind'], result: unknown, state: Job['state'] = 'succeeded', progress: Job['progress'] = {}): Job =>
  ({ id, kind, state, result, progress, capsule_id: capsule.id, attempts: 1, error: null, cancel_requested: false, created_at: '', finished_at: '' }) as Job;
const reduced = job('r1', 'minimize', reduction);
const compared = job('c1', 'compare', { source_job: 'r1', broken, fixed, execution: 'native' });
const exported = job('e1', 'verify_export', { source_job: 'r1', verified: true });
const all = (row: { blocks: { indexes: number[] }[] }) => row.blocks.flatMap(block => block.indexes);

test('the real sample narrows 8, 4, 3', () => {
  const sizes = (position: number) => rowsAt(reduction, capsule, position).map(row => row.indexes.length);
  assert.deepEqual(sizes(2), [8]);
  assert.deepEqual(sizes(3), [8, 4]);
  assert.deepEqual(sizes(5), [8, 4]);
  assert.deepEqual(sizes(12), [8, 4, 3]);
  assert.deepEqual(rowsAt(reduction, capsule, 12).at(-1), { check: 7, indexes: [5, 6, 7], skipped: 0 });
});

test('a result without history shows only its start and end', () => {
  const old = { ...reduction, trail: undefined };
  assert.deepEqual(rowsAt(old, capsule, 0).map(row => [row.check, row.indexes.length]), [[null, 8], [null, 3]]);
  // The kept steps are looked up, never assumed to be the last ones.
  const early = { ...reduction.capsule, actions: [capsule.actions[1], capsule.actions[2]] };
  assert.deepEqual(rowsAt({ capsule: early }, capsule, 0).at(-1)?.indexes, [1, 2]);
  assert.deepEqual(storyOf([job('r0', 'minimize', { ...reduction, trail: reduction.trail!.slice(9) })]).trail, []);
});

test('many shrinks collapse the middle', () => {
  const trail = Array.from({ length: 12 }, (_, index) => ({ number: index + 1, stage: 'requests' as const, steps: [[index + 1, 19]] as [number, number][], bytes: 1, outcome: 'same_failure' as const, ms: 1 }));
  const long = { ...capsule, actions: Array.from({ length: 20 }, (_, index) => ({ ...capsule.actions[0], id: `s${index}` })) };
  const rows = rowsAt({ ...reduction, trail }, long, 11);
  assert.equal(rows.length, 6);
  assert.equal(rows.reduce((sum, row) => sum + row.skipped, 0), 7);
  assert.equal(rows.at(-1)?.indexes.length, 8);
  assert.deepEqual(rowsAt({ ...reduction, trail }, long, 2).map(row => row.indexes.length), [20, 19, 18, 17]);
});

test('303 steps group into few blocks and keep the failing step alone', () => {
  const [health, order] = [capsule.actions[0], capsule.actions[5]];
  const actions = Array.from({ length: 302 }, (_, index) => ({ ...(index % 7 ? health : order), id: `s${index}` }));
  const long = { ...capsule, actions: [...actions, capsule.actions[7]] };
  const indexes = long.actions.map((_, index) => index);
  for (const capacity of [3, 4, 9]) {
    const blocks = groupSteps(long, indexes, capacity);
    assert.ok(blocks.length <= capacity, `${blocks.length} > ${capacity}`);
    assert.deepEqual(blocks.at(-1), { indexes: [302], failing: true });
    assert.deepEqual(all({ blocks }), indexes);
  }
  const middle = { ...long, predicate: { ...long.predicate, action_id: 's150' } };
  const blocks = groupSteps(middle, indexes, 4);
  assert.ok(blocks.length <= 4);
  assert.deepEqual(blocks.find(block => block.failing)?.indexes, [150]);
  assert.deepEqual(all({ blocks }), indexes);
});

test('no step disappears when there is room for only two blocks', () => {
  const middle = { ...capsule, predicate: { ...capsule.predicate, action_id: capsule.actions[5].id } };
  const blocks = groupSteps(middle, [0, 5, 6, 7], 2);
  assert.deepEqual([all({ blocks }), blocks.find(block => block.failing)?.indexes], [[0, 5, 6, 7], [5]]);
});

test('repeated neighbours merge before anything else is bundled', () => {
  assert.deepEqual(groupSteps(capsule, [0, 1, 2, 3, 4, 5, 6, 7], 4).map(block => block.indexes), [[0, 1, 2, 3, 4], [5, 6], [7]]);
  assert.equal(groupSteps(capsule, [0, 1, 2, 3, 4, 5, 6, 7], 8).length, 8);
});

test('each check is explained from what was actually tried', () => {
  assert.equal(explainCheck(reduction, 8, 0), 'All 8 steps cause the bug again.');
  assert.equal(explainCheck(reduction, 8, 3), 'Without steps 1 to 4, the bug still happens. They are removed.');
  assert.equal(explainCheck(reduction, 8, 4), 'Without steps 5 and 6, the bug disappears. They stay for now.');
  assert.equal(explainCheck(reduction, 8, 5), 'Without step 7, the bug disappears. It stays.');
  assert.match(explainCheck(reduction, 8, 8), /^Sending less information \(818 → \d+ B\)|^Sending less information/);
  assert.equal(explainCheck(reduction, 8, 12), 'The 3 remaining steps cause the bug again.');
});

test('runs split at the repeated order, or at the checked step when nothing earlier differs', () => {
  assert.equal(firstSplit(reduction.capsule, broken, fixed), 'duplicate');
  assert.equal(firstSplit(samples.timeout.reduction.capsule, samples.timeout.broken, samples.timeout.fixed), 'audit');
  assert.equal(firstSplit(samples.inventory.reduction.capsule, samples.inventory.broken, samples.inventory.fixed), 'duplicate');
});

test('services get their own lane and untimed recordings are spaced evenly', () => {
  const map = lanes(capsule);
  assert.equal(map.timed, true);
  assert.deepEqual(map.services.map(service => [service.host, service.calls.length]), [['payment.invalid', 2]]);
  assert.equal(map.start, capsule.actions[0].elapsed_ms);
  const untimed = lanes({ ...capsule, actions: capsule.actions.map(action => ({ ...action, elapsed_ms: null })) });
  assert.equal(untimed.timed, false);
  assert.deepEqual(untimed.steps.map(step => step.at), [0, 1, 2, 3, 4, 5, 6, 7]);
});

test('one next step at every stage', () => {
  const next = (...jobs: Job[]) => nextStep(capsule, storyOf(jobs));
  const replayed = job('p1', 'replay', { ...broken, outcome: 'same_failure' });
  assert.equal(next(), 'replay');
  assert.equal(next(replayed), 'minimize');
  assert.equal(next(reduced, replayed), 'compare');
  assert.equal(next(compared, reduced, replayed), 'export');
  assert.equal(next(exported, compared, reduced, replayed), 'download');
  assert.equal(next(job('c2', 'compare', { source_job: 'r1', broken, fixed: broken, execution: 'native' }), reduced), 'compare');
  assert.equal(nextStep({ ...capsule, complete: false }, storyOf([])), null);
});

test('proof from an older reduction never appears under a newer one', () => {
  const newer = job('r2', 'minimize', reduction);
  const story = storyOf([newer, exported, compared, reduced]);
  assert.deepEqual([story.reductionJob?.id, story.comparison, story.verifiedExport, story.state], ['r2', undefined, undefined, 'shrunk']);
  assert.equal(storyOf([exported, compared, reduced]).state, 'proven');
});

test('unconfirmed, cancelled and running reductions are told apart', () => {
  const failed = job('r3', 'minimize', { ...reduction, reason: 'validation_failed' });
  assert.equal(storyOf([failed]).state, 'unconfirmed');
  const after = storyOf([failed, compared, exported, reduced]);
  assert.deepEqual([after.reductionJob?.id, after.state, after.failedAttempt?.id], ['r1', 'proven', 'r3']);
  assert.equal(storyOf([reduced, failed]).failedAttempt, undefined);
  const cancelled = job('r4', 'minimize', null, 'cancelled', { trail: reduction.trail?.slice(0, 4) });
  assert.deepEqual([storyOf([cancelled]).state, storyOf([cancelled]).trail.length], ['unconfirmed', 4]);
  assert.equal(nextStep(capsule, storyOf([cancelled])), 'minimize');
  const running = job('r5', 'minimize', null, 'running', { trail: reduction.trail?.slice(0, 5) });
  assert.deepEqual([storyOf([running, reduced]).state, storyOf([running, reduced]).trail.length], ['shrinking', 5]);
  assert.equal(storyOf([job('r6', 'minimize', { ...reduction, reason: 'budget_exhausted' })]).limited, true);
});
