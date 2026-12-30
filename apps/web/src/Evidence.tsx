import { useState } from 'react';
import { AlertTriangle } from 'lucide-react';
import { pretty } from './api';
import { friendlyValue, stepLabel } from './language';
import type { Capsule, RecordedAction, ReplayResult } from './types';
import { Code, ReadableData, Tag } from './ui';

export function Evidence({ capsule, action, replay, technical }: { capsule: Capsule; action: RecordedAction; replay?: ReplayResult; technical: boolean }) {
  const [mode, setMode] = useState<'response' | 'request' | 'replay'>('response');
  const dependencies = capsule.dependencies.filter(item => item.scope === action.id);
  const observed = replay?.responses[action.id];
  const shown = mode === 'replay' && !observed ? 'response' : mode;
  const value = shown === 'request' ? action.request.body : shown === 'replay' && observed ? observed.body : action.response.body;
  const failing = action.id === capsule.predicate.action_id;
  const number = capsule.actions.indexOf(action) + 1;
  return <section className="evidence" aria-label="Selected step">
    <div className="evidence-about">
      <h2>Step {number}: {stepLabel(capsule, action)}</h2>
      <p className="route"><code>{action.request.method} {action.request.path}</code> <Tag tone={failing ? 'rose' : 'neutral'}>{action.response.status}</Tag></p>
      {failing && <div className="assertion"><AlertTriangle size={17} aria-hidden="true" /><div><strong>The problem appears here</strong><p>{friendlyValue(capsule.predicate.equals)}. {capsule.predicate.healthy_equals === null ? 'A healthy run finds no problem.' : `A healthy run gives ${friendlyValue(capsule.predicate.healthy_equals)}.`}</p>{technical && <code>{capsule.predicate.field} = {pretty(capsule.predicate.equals)}</code>}</div></div>}
      <details className="details"><summary>Replies from other services ({dependencies.length})</summary><p className="muted small">These saved replies are reused during checks, so the app does not contact those services again.</p>{dependencies.slice(0, 20).map(item => <div className="dependency" key={item.id}><p><code>{item.method} {item.url}</code> <Tag>{item.error === 'timeout' ? 'Reply took too long' : item.error ?? item.response?.status}</Tag></p><Code value={item.response?.body ?? { error: item.error }} /></div>)}{dependencies.length > 20 && <p className="muted small">Showing the first 20. Save the recording to see the rest.</p>}</details>
      {technical && <details className="details"><summary>Developer details</summary><Code value={{ action_id: action.id, trace_id: action.trace_id, requires: action.requires, controlled_inputs: capsule.controlled_values.filter(item => item.scope === action.id) }} /></details>}
    </div>
    <div className="evidence-data">
      <div className="segmented" role="group" aria-label="Saved information"><button aria-pressed={shown === 'response'} onClick={() => setMode('response')}>Recorded result</button><button aria-pressed={shown === 'request'} onClick={() => setMode('request')}>Information sent</button>{observed && <button aria-pressed={shown === 'replay'} onClick={() => setMode('replay')}>Latest run</button>}</div>
      {technical ? <Code value={value} /> : <><ReadableData value={value} /><details className="details"><summary>Show raw data (JSON)</summary><Code value={value} /></details></>}
    </div>
  </section>;
}
