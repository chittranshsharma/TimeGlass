import { proves, type Next, type Story } from './story';
import type { Capsule, Job, RecordedAction, Reduction, Outcome } from './types';

export const humanize = (text: string) => text.replace(/[_-]/g, ' ').replace(/([a-z])([A-Z])/g, '$1 $2').replace(/^./, value => value.toUpperCase());
export const outcomeLabels: Record<Outcome, string> = {
  same_failure: 'The same problem happened again', passed: 'The bug did not happen',
  different_failure: 'A different problem happened', invalid_scenario: 'This recording cannot be tested yet',
  inconclusive: 'There is not enough evidence to confirm the result',
};
export const outcomeShort: Record<Outcome, string> = {
  same_failure: 'Same bug', passed: 'Passes', different_failure: 'A different problem', invalid_scenario: 'Could not run', inconclusive: 'Not clear',
};
export const nextLabels: Record<Next, string> = {
  replay: 'Run it again', minimize: 'Find the steps that matter', compare: 'Check the fix', export: 'Prepare a test', download: 'Download the test',
};
export const samples = [
  { defect: 'duplicate', fixture: 'checkout-v1' }, { defect: 'timeout', fixture: 'timeout-v1' }, { defect: 'inventory', fixture: 'inventory-v1' },
];
export const date = (value: string) => value ? new Date(value).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : 'at an unknown time';
export const exampleNames: Record<string, string> = {
  'checkout-v1': 'An order was created twice', 'timeout-v1': 'An order was repeated after a timeout', 'inventory-v1': 'More items were reserved than were available',
};
const sampleProjects = ['checkout-demo', 'payment-retry', 'inventory-consistency'];
/** Someone's own recording may name a built-in fixture, so the project must match too. */
export const isSample = (item: { fixture?: string | null; project: string }) => (item.fixture ?? '') in exampleNames && sampleProjects.includes(item.project);
export const exampleDescriptions: Record<string, string> = {
  'checkout-v1': 'The shop received the same order update twice and created a duplicate.',
  'timeout-v1': 'A simulated payment service took too long to reply. The app tried again and recorded the order twice.',
  'inventory-v1': 'The shop started with five items. Two reservations of three items each left the stock below zero.',
};
export function stepLabel(capsule: Capsule, action: RecordedAction): string {
  if (!isSample(capsule)) return `${action.request.method} ${action.request.path}`;
  const path = action.request.path.split('?')[0];
  if (path === '/health') return 'Check that the app is available';
  if (path === '/audit') return 'Check the final result';
  if (path === '/webhook') {
    const previous = capsule.actions.slice(0, capsule.actions.indexOf(action));
    return previous.some(item => item.request.path === '/webhook') ? 'Receive the order update again' : 'Receive an order update';
  }
  if (path === '/charge') return 'Try to confirm the payment';
  if (path === '/reserve') {
    const body = action.request.body as {quantity?: unknown} | null;
    return typeof body?.quantity === 'number' ? `Reserve ${body.quantity} items` : 'Reserve items from the shop';
  }
  return `${action.request.method} ${action.request.path}`;
}
/** Fits inside a hourglass block. */
export function shortLabel(capsule: Capsule, action: RecordedAction): string {
  const path = action.request.path.split('?')[0];
  if (!isSample(capsule)) return path;
  if (path === '/webhook') return stepLabel(capsule, action).endsWith('again') ? 'Order again' : 'Order';
  if (path === '/reserve') return stepLabel(capsule, action).replace(' items', '');
  return ({ '/health': 'Health', '/audit': 'Final check', '/charge': 'Payment' } as Record<string, string>)[path] ?? path;
}
export function searchEnded(attempt: Job): string {
  if (attempt.state === 'cancelled') return 'You stopped the search, so no shorter version was confirmed.';
  if (attempt.state === 'failed') return 'The search could not finish, so no shorter version was confirmed.';
  return (attempt.result as Reduction).reason === 'unstable_baseline'
    ? 'The bug did not happen every time, so no step could safely be removed.'
    : 'The shorter version did not bring the bug back when it was checked again.';
}
/** The one sentence above the hourglass. Every number comes from a recorded job. */
export function storyLine(capsule: Capsule, story: Story): string {
  const total = capsule.actions.length;
  const { reduction, comparison, failedAttempt } = story;
  if (!capsule.complete && !reduction) return `${total} steps were recorded, but some information is missing, so this recording cannot be checked.`;
  if (story.state === 'unconfirmed' && failedAttempt) return searchEnded(failedAttempt);
  if (!reduction) return story.reproduced ? `The bug came back. Next, find out which of the ${total} steps cause it.` : `${total} steps were recorded. First, check that the bug happens again.`;
  const kept = reduction.reduced_actions;
  const cause = kept === total ? `All ${total} steps are needed to cause this bug.` : `${kept} of ${total} steps are enough to cause this bug.`;
  if (!comparison) return cause;
  if (!proves(comparison)) return `${cause} The fix is not proven yet.`;
  return story.verifiedExport ? `${cause} The fixed version passes, and the test file catches the bug.` : `${cause} The fixed version passes.`;
}
export const jobNames: Record<Job['kind'], string> = { replay: 'Run it again', minimize: 'Find the steps that matter', compare: 'Check the fix', explain: 'AI explanation', verify_export: 'Prepare a test' };
export function friendlyValue(value: unknown): string {
  if (value === null) return 'None';
  if (value === true) return 'Yes';
  if (value === false) return 'No';
  if (typeof value === 'string') {
    if (value === 'duplicate_order') return 'An order was created more than once';
    if (value === 'negative_stock') return 'Stock fell below zero';
    return value;
  }
  if (Array.isArray(value)) return value.length ? value.slice(0, 8).map(friendlyValue).join(', ') + (value.length > 8 ? '…' : '') : 'No items';
  if (typeof value === 'object') return Object.entries(value as Record<string, unknown>).slice(0, 6).map(([key, item]) => `${humanize(key)}: ${item !== null && typeof item === 'object' && !(Array.isArray(item) && item.every(entry => typeof entry !== 'object')) ? 'See details' : friendlyValue(item)}`).join('; ');
  return String(value);
}
export function friendlyError(error: unknown): string {
  const message = error instanceof Error ? error.message : String(error);
  if (/failed to fetch|fetch failed|networkerror|load failed|database unavailable/i.test(message)) return 'Timeglass could not connect. Check that the app is running, then reload this page.';
  if (/provider unavailable/i.test(message)) return 'This AI service is not connected. Check its settings or continue with AI turned off.';
  if (/integrity|invalid capsule|invalid.*json/i.test(message)) return 'This recording could not be opened. Choose a valid Timeglass recording file.';
  if (/rate limit|429/i.test(message)) return 'The AI service has reached its current limit. Try again later; your recording is still saved.';
  return message;
}
