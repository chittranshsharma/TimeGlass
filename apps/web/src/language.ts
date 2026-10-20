import type { Capsule, RecordedAction, Outcome } from './types';

export const humanize = (text: string) => text.replace(/[_-]/g, ' ').replace(/([a-z])([A-Z])/g, '$1 $2').replace(/^./, value => value.toUpperCase());
export const outcomeLabels: Record<Outcome, string> = {
  same_failure: 'The same problem happened again', passed: 'The fix passed this check',
  different_failure: 'A different problem happened', invalid_scenario: 'This recording cannot be tested yet',
  inconclusive: 'There is not enough evidence to confirm the result',
};
export const exampleNames: Record<string, string> = {
  'checkout-v1': 'An order was created twice', 'timeout-v1': 'An order was repeated after a timeout', 'inventory-v1': 'More items were reserved than were available',
};
export const exampleDescriptions: Record<string, string> = {
  'checkout-v1': 'The shop received the same order update twice and created a duplicate. Try the recording to see which steps are needed to make it happen again.',
  'timeout-v1': 'A payment service took too long to reply. The app tried again and recorded the order twice. The example uses simulated payments.',
  'inventory-v1': 'The shop started with five items. Two reservations of three items each left the stock below zero.',
};
export function stepLabel(capsule: Capsule, action: RecordedAction): string {
  if (!(capsule.fixture in exampleNames)) return `${action.request.method} ${action.request.path}`;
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
  if (typeof value === 'object') return Object.entries(value as Record<string, unknown>).slice(0, 6).map(([key, item]) => `${humanize(key)}: ${item !== null && typeof item === 'object' ? 'See details' : friendlyValue(item)}`).join(' · ');
  return String(value);
}
export function friendlyError(error: unknown): string {
  const message = error instanceof Error ? error.message : String(error);
  if (/fetch|network|database unavailable/i.test(message)) return 'Timeglass could not connect. Check that the app is running, then try Refresh.';
  if (/provider unavailable/i.test(message)) return 'This AI service is not connected. Check its settings or continue with AI turned off.';
  if (/integrity|invalid capsule|invalid.*json/i.test(message)) return 'This recording could not be opened. Choose a valid Timeglass recording file.';
  if (/rate limit|429/i.test(message)) return 'The AI service has reached its current limit. Try again later; your recording is still saved.';
  return message;
}
