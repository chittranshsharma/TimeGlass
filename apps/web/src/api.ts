/** Only the static demo build contains this module. It answers from recorded files. */
export const demo = import.meta.env.MODE === 'demo' ? await import('./demo') : null;
export const fileUrl = (path: string) => demo ? demo.file(path) : `/api/v1${path}`;
export async function api<T>(path: string, data?: unknown): Promise<T> {
  if (demo) return demo.answer(path, data) as Promise<T>;
  const response = await fetch(`/api/v1${path}`, data === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) });
  if (!response.ok) {
    const body = await response.json().catch(() => ({ detail: 'The server did not return a valid response.' }));
    throw new Error(typeof body.detail === 'string' ? body.detail : `Request rejected (${response.status}). Check the input and try again.`);
  }
  return response.json() as Promise<T>;
}

export const formatBytes = (bytes: number | undefined) => bytes == null || !Number.isFinite(bytes) ? 'not recorded' : bytes < 1024 ? `${bytes} B` : bytes < 1024 * 1024 ? `${(bytes / 1024).toFixed(1)} KB` : `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
export const pretty = (value: unknown) => JSON.stringify(value, null, 2) ?? 'null';
