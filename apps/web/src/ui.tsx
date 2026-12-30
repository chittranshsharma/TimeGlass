import { useId, useRef, type ReactNode } from 'react';
import { AlertTriangle, Info, X } from 'lucide-react';
import { pretty } from './api';
import { friendlyError, friendlyValue, humanize } from './language';

export function Tag({ children, tone = 'neutral' }: { children: ReactNode; tone?: 'neutral' | 'teal' | 'rose' | 'sand' }) {
  return <span className={`tag ${tone}`}>{children}</span>;
}

export function Notice({ children, tone = 'neutral', action }: { children: ReactNode; tone?: 'neutral' | 'danger'; action?: ReactNode }) {
  const Icon = tone === 'danger' ? AlertTriangle : Info;
  return <div className={`notice ${tone}`} role={tone === 'danger' ? 'alert' : undefined}><Icon size={17} aria-hidden="true" /><span>{children}</span>{action}</div>;
}

export function ErrorMessage({ error, onDismiss }: { error: unknown; onDismiss?: () => void }) {
  if (!error) return null;
  return <Notice tone="danger" action={onDismiss && <button className="icon-button" aria-label="Dismiss error" onClick={onDismiss}><X size={16} /></button>}>{friendlyError(error)}</Notice>;
}

/** A native popover: the browser handles Escape, outside clicks, focus order and stacking. */
export function Menu({ trigger, label, className = 'button', disabled, children }: { trigger: ReactNode; label?: string; className?: string; disabled?: boolean; children: ReactNode }) {
  const id = useId();
  const panel = useRef<HTMLDivElement>(null);
  return <span className="menu-anchor">
    <button className={className} popoverTarget={id} aria-label={label} title={label} disabled={disabled}>{trigger}</button>
    <div id={id} popover="auto" ref={panel} className="menu" onClick={event => { if ((event.target as Element).closest('button, a')) panel.current?.hidePopover(); }}>{children}</div>
  </span>;
}

export function Code({ value }: { value: unknown }) {
  const full = pretty(value);
  const text = full.slice(0, 32000);
  const tokens = text.split(/("(?:\\.|[^"\\])*"\s*:|"(?:\\.|[^"\\])*"|\b(?:true|false|null)\b|\b-?\d+(?:\.\d+)?\b)/g);
  return <><pre className="code-block" tabIndex={0} aria-label="JSON evidence"><code>{tokens.map((token, index) => <span key={index} className={/^".*":$/.test(token) ? 'json-key' : token.startsWith('"') ? 'json-string' : /^(true|false|null)$/.test(token) ? 'json-literal' : /^-?\d/.test(token) ? 'json-number' : ''}>{token}</span>)}</code></pre>{full.length > text.length && <p className="muted small">Preview limited to 32,000 characters. Save the recording to see everything.</p>}</>;
}

export function ReadableData({ value }: { value: unknown }) {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) return <p className="readable-value">{friendlyValue(value)}</p>;
  const entries = Object.entries(value as Record<string, unknown>);
  return <><dl className="readable-data">{entries.slice(0, 12).map(([key, item]) => <div key={key}><dt>{humanize(key)}</dt><dd>{friendlyValue(item)}</dd></div>)}</dl>{entries.length > 12 && <p className="muted small">Open the raw data to see all fields.</p>}</>;
}
