import type { CSSProperties, PointerEvent } from 'react';
import { stepLabel } from './language';
import { lanes } from './story';
import type { Capsule } from './types';

/** Drag along a lane, or use the arrow keys: 3 steps and 1,000 steps work the same way. */
export function TimeMap({ capsule, selected, onSelect }: { capsule: Capsule; selected: string; onSelect: (id: string) => void }) {
  const map = lanes(capsule);
  const span = Math.max(map.end - map.start, 0.001);
  const left = (at: number) => `${((at - map.start) / span) * 100}%`;
  const index = Math.max(0, map.steps.findIndex(step => step.id === selected));
  const current = map.steps[index];
  const times = new Map(map.steps.map(step => [step.id, step.at]));
  const pick = (event: PointerEvent<HTMLElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    const time = map.start + ((event.clientX - box.left) / box.width) * span;
    const distance = (step: typeof current) => Math.max(step.at - time, time - step.at - step.duration, 0);
    const id = map.steps.reduce((best, step) => distance(step) < distance(best) ? step : best).id;
    if (id !== selected) onSelect(id);
  };
  const scrub = {
    onPointerDown: (event: PointerEvent<HTMLElement>) => { event.currentTarget.setPointerCapture(event.pointerId); pick(event); },
    onPointerMove: (event: PointerEvent<HTMLElement>) => { if (event.buttons === 1) pick(event); },
  };
  return <section className="time-map" aria-label="Time map">
    <div className="lanes" style={{ '--at': left(current.at) } as CSSProperties}>
      <span className="lane-name">Your app</span>
      <div className="lane" {...scrub}>{map.steps.map(step => <span key={step.id} className={`bar ${step.id === selected ? 'selected' : ''} ${step.id === capsule.predicate.action_id ? 'failing' : ''}`} style={{ left: left(step.at), width: `${(step.duration / span) * 100}%` }} />)}<span className="playhead" /></div>
      {map.services.map(service => { const seen = new Map<string, number>(); return <div className="lane-group" key={service.host}><span className="lane-name">{service.host}</span><div className="lane" {...scrub}>{service.calls.map(call => {
        const place = seen.get(call.scope) ?? 0;
        seen.set(call.scope, place + 1);
        return <span key={call.id} className={`dot ${call.scope === selected ? 'selected' : ''} ${call.error ? 'error' : ''}`} title={call.error ? 'No reply arrived in time' : 'Saved reply'} style={{ left: `min(${left(times.get(call.scope) ?? map.start)} + ${place * 14}px, 100% - 10px)` }} />;
      })}<span className="playhead" /></div></div>; })}
      <input className="lane-keys" type="range" min={0} max={map.steps.length - 1} value={index} onChange={event => onSelect(map.steps[Number(event.target.value)].id)} aria-label="Step" aria-valuetext={`Step ${index + 1}: ${stepLabel(capsule, capsule.actions[index])}`} />
    </div>
    <p className="muted small">{map.timed ? `${span.toFixed(1)} ms from first to last step. Step ${index + 1} took ${current.duration.toFixed(1)} ms.` : 'Timing not recorded, so steps are evenly spaced.'}{map.services.length > 0 && ' Dots show which step asked another service. When each reply arrived was not recorded.'}</p>
  </section>;
}
