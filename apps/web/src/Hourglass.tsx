import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from 'react';
import { AlertTriangle, CheckCircle2, ChevronLeft, ChevronRight, CircleHelp, Pause, Play } from 'lucide-react';
import { formatBytes } from './api';
import { friendlyValue, outcomeShort, shortLabel, stepLabel } from './language';
import { explainCheck, expand, groupSteps, rowsAt, type Block, type Row, type Story } from './story';
import type { Capsule, ReplayResult } from './types';
import { Menu } from './ui';

const BLOCK = 56;
const GAP = 6;
const TOP = 34;
const PITCH = 88;
const BULB = 216;
const PLATE = 9;

interface Placed extends Block { x: number; width: number }
interface PlacedRow { row: Row; y: number; blocks: Placed[] }

/** 1 at the plate, 0 at the neck: a full bulb that meets the neck without a kink. */
const bulb = (t: number) => 0.5 + 0.5 * Math.cos(Math.PI * Math.min(1, Math.max(0, t)) ** 1.5);

/** `rows` are drawn at the places they have among `all`, so the glass keeps its shape while the history plays. */
function layout(capsule: Capsule, rows: Row[], all: Row[], width: number, settled: boolean) {
  const narrow = width < 620;
  const smallest = narrow ? 62 : 86;
  const largest = 132;
  const room = Math.max(3, all.length - (settled ? 1 : 0));
  const neckTop = TOP + room * PITCH;
  const neckBottom = neckTop + BLOCK;
  const height = neckBottom + 14 + BULB + PLATE;
  const last = all[all.length - 1];
  const most = width * (narrow ? 0.68 : 0.6);
  const neckCount = settled ? groupSteps(capsule, last.indexes, Math.max(2, Math.floor((most - 24 + GAP) / (smallest + GAP)))).length : 3;
  const neck = Math.min(most, Math.max(width * 0.26, neckCount * ((narrow ? smallest : 104) + GAP) + 24));
  const glass = (y: number) => y <= neckTop - 14 ? neck + (width - neck) * bulb((y - PLATE) / (neckTop - 14 - PLATE))
    : y <= neckBottom + 14 ? neck : neck + (width - neck) * bulb(1 - (y - neckBottom - 14) / BULB);
  const placed = rows.map((row, index): PlacedRow => {
    const y = settled && all.length > 1 ? TOP + (index * room * PITCH) / (all.length - 1) : TOP + index * PITCH;
    const available = Math.min(glass(y), glass(y + BLOCK)) - (narrow ? 12 : 28);
    const blocks = groupSteps(capsule, row.indexes, Math.max(2, Math.floor((available + GAP) / (smallest + GAP))));
    const size = Math.min(largest, (available - GAP * (blocks.length - 1)) / blocks.length);
    const from = (width - size * blocks.length - GAP * (blocks.length - 1)) / 2;
    return { row, y, blocks: blocks.map((block, at) => ({ ...block, x: from + at * (size + GAP), width: size })) };
  });
  return { placed, glass, neckTop, neckBottom, height };
}

function outline(width: number, height: number, glass: (y: number) => number) {
  const right: string[] = [];
  const left: string[] = [];
  for (let y = PLATE; y <= height - PLATE; y += 4) {
    const half = (glass(y) - 3) / 2;
    right.push(`${(width / 2 + half).toFixed(1)} ${y}`);
    left.unshift(`${(width / 2 - half).toFixed(1)} ${y}`);
  }
  return `M${right.join('L')}L${left.join('L')}Z`;
}

const strand = (x1: number, y1: number, x2: number, y2: number) => `M${x1} ${y1}C${x1} ${(y1 + y2) / 2} ${x2} ${(y1 + y2) / 2} ${x2} ${y2}`;

/** Every surviving step is drawn from one row to the next. Thicker strands carry more steps. */
function strandsBetween(above: PlacedRow, below: PlacedRow) {
  const target = new Map(below.blocks.flatMap((block, at) => block.indexes.map(index => [index, at] as const)));
  return above.blocks.flatMap(block => {
    const counts = new Map<number, number>();
    for (const index of block.indexes) { const at = target.get(index); if (at !== undefined) counts.set(at, (counts.get(at) ?? 0) + 1); }
    return [...counts].map(([at, count]) => {
      const to = below.blocks[at];
      return { d: strand(block.x + block.width / 2, above.y + BLOCK, to.x + to.width / 2, below.y), width: 2.5 + 2 * Math.log2(count), failing: block.failing, key: `${block.indexes[0]}-${at}` };
    });
  });
}

function valueAt(capsule: Capsule, run: ReplayResult): unknown {
  const body = run.responses[capsule.predicate.action_id]?.body;
  return capsule.predicate.field.split('.').reduce<unknown>((value, key) => value !== null && typeof value === 'object' ? (value as Record<string, unknown>)[key] : undefined, body);
}

function Version({ side, capsule, run }: { side: 'broken' | 'fixed'; capsule: Capsule; run?: ReplayResult }) {
  const value = run && valueAt(capsule, run);
  const Icon = !run ? null : run.outcome === 'passed' ? CheckCircle2 : run.outcome === 'same_failure' ? AlertTriangle : CircleHelp;
  return <div className={`version ${side} ${run?.outcome ?? 'empty'}`}>
    <h3>{side === 'broken' ? 'Broken version' : 'Fixed version'}</h3>
    {run ? <><p className="verdict">{Icon && <Icon size={17} aria-hidden="true" />}{outcomeShort[run.outcome]}</p><p>{run.outcome === 'passed' ? 'No problem found' : value == null ? '' : friendlyValue(value)}</p></>
      : <p>{side === 'broken' ? 'The bug should return here' : 'The fix should pass here'}</p>}
  </div>;
}

interface Props {
  capsule: Capsule; story: Story; selected: string; technical: boolean; autoPlay?: boolean;
  onSelect: (id: string) => void;
}

let autoPlayed = false;

export function Hourglass({ capsule, story, selected, technical, autoPlay = false, onSelect }: Props) {
  const frame = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  // null follows the newest check, so a running reduction stays live.
  const [position, setPosition] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const { trail, reduction, comparison } = story;
  const live = story.state === 'shrinking';
  const end = Math.max(0, trail.length - 1);
  const at = Math.min(position ?? end, end);
  const atEnd = at === end;

  useLayoutEffect(() => {
    const element = frame.current;
    if (!element) return;
    const measure = () => setWidth(Math.floor(element.clientWidth));
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const source = live ? story.running?.id : story.reductionJob?.id ?? story.failedAttempt?.id;
  useEffect(() => { setPosition(null); setPlaying(false); }, [source, capsule.id]);
  useEffect(() => {
    if (!autoPlay || autoPlayed || !reduction || !trail.length || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    autoPlayed = true;
    setPosition(0);
    setPlaying(true);
    // Only when a finished reduction first arrives.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoPlay, story.reductionJob?.id]);
  useEffect(() => {
    if (!playing) return;
    if (atEnd) { setPlaying(false); setPosition(null); return; }
    const shrank = trail[at]?.stage === 'requests' && trail[at].outcome === 'same_failure';
    const timer = window.setTimeout(() => setPosition(at + 1), shrank ? 1300 : 650);
    return () => window.clearTimeout(timer);
  }, [playing, at, atEnd, trail]);

  const total = capsule.actions.length;
  const settled = !!reduction && !live;
  // While a new search runs, the previous result must not appear as its progress.
  const history = { trail, capsule: live ? undefined : reduction?.capsule };
  const complete = rowsAt(history, capsule, end);
  // A reduction that removed nothing still has a neck: every step.
  const neckRow: Row = { check: null, indexes: complete[complete.length - 1].indexes, skipped: 0 };
  const finalRows = settled && complete.length === 1 ? [...complete, neckRow] : complete;
  const shown = settled && atEnd ? finalRows : rowsAt(history, capsule, at);
  const { placed, glass, neckTop, neckBottom, height } = layout(capsule, shown, finalRows, Math.max(width, 280), settled);
  const check = trail[at];
  const tried = check && check.stage === 'requests' && check.outcome !== 'same_failure' ? new Set(expand(check.steps)) : null;
  const proof = atEnd && settled ? comparison : undefined;
  const lastRow = placed[placed.length - 1];
  const middle = width / 2;
  const split = neckBottom + 26;
  const floor = height - PLATE;
  const shape = width ? outline(width, height, glass) : '';
  const move = (next: number) => { setPlaying(false); setPosition(next >= end ? null : Math.max(0, next)); };

  return <section className={`hourglass ${story.state}`} aria-label="How the recording narrows to the steps that matter">
    <div className="glass" ref={frame} style={{ height }}>
      {width > 0 && <svg width={width} height={height} aria-hidden="true">
        <defs><clipPath id="glass-shape"><path d={shape} /></clipPath></defs>
        <path className="glass-body" d={shape} />
        <g clipPath="url(#glass-shape)">
          {proof && [['broken', width * 0.25], ['fixed', width * 0.75]].map(([side, center]) => <path key={side} className={`mound ${side} ${proof[side as 'broken' | 'fixed'].outcome}`}
            d={`M${side === 'broken' ? 0 : middle} ${floor}V${floor - 74}Q${center} ${floor - 178} ${side === 'broken' ? middle : width} ${floor - 74}V${floor}Z`} />)}
          <path className="glass-divide" d={`M${middle} ${split + 34}V${floor}`} />
        </g>
        {placed.slice(1).map((below, index) => <g key={below.row.check ?? `end-${index}`} className="strands" style={{ '--row': index } as CSSProperties}>
          {strandsBetween(placed[index], below).map(item => <path key={item.key} className={item.failing ? 'failing' : ''} pathLength={1} d={item.d} strokeWidth={item.width} />)}
        </g>)}
        {proof && lastRow && <g className="strands proof" style={{ '--row': placed.length - 1 } as CSSProperties}>
          {lastRow.blocks.map(block => <path key={block.indexes[0]} className={block.failing ? 'failing' : ''} pathLength={1} d={strand(block.x + block.width / 2, lastRow.y + BLOCK, middle, split)} strokeWidth={2.5} />)}
          <path className={`ribbon ${proof.broken.outcome}`} pathLength={1} d={strand(middle, split, width * 0.25, floor - 118)} />
          <path className={`ribbon ${proof.fixed.outcome}`} pathLength={1} d={strand(middle, split, width * 0.75, floor - 118)} />
        </g>}
        <rect className="plate" width={width} height={PLATE} rx={PLATE / 2} />
        <rect className="plate" y={height - PLATE} width={width} height={PLATE} rx={PLATE / 2} />
      </svg>}
      {width > 0 && placed.map((line, index) => {
        const next = placed[index + 1];
        const kept = next && new Set(next.row.indexes);
        const matters = settled || index > 0;
        const beside = Math.max(...line.blocks.map(block => block.x + block.width));
        return <ol key={line.row.check ?? `row-${index}`} className="glass-row" style={{ top: line.y, '--row': index } as CSSProperties} aria-label={index === 0 ? `${total} recorded steps` : `${line.row.indexes.length} steps left`}>
          {index > 0 && <li className="row-note" aria-hidden="true" style={beside + 120 < width ? { left: beside + 12, top: 18, transform: 'none' } : undefined}>{line.row.skipped > 0 && `${line.row.skipped} more rounds, `}{line.row.indexes.length} {line.row.indexes.length === 1 ? 'step' : 'steps'} left</li>}
          {line.blocks.map(block => {
            const staying = kept ? block.indexes.filter(value => kept.has(value)).length : block.indexes.length;
            const removed = staying === 0;
            const trial = !next && !!tried && !block.indexes.some(value => tried.has(value));
            const state = removed ? 'removed' : trial ? 'trial' : matters && (kept || index > 0) ? 'kept' : '';
            return <StepBlock key={block.indexes[0]} capsule={capsule} block={block} staying={staying} state={state} falling={removed && next === lastRow && check?.number === next.row.check} selected={selected} technical={technical} onSelect={onSelect} />;
          })}
        </ol>;
      })}
      {width > 0 && !(settled && placed.length === finalRows.length) && <p className="neck-note" style={{ top: neckTop, width: glass(neckTop) - 20 }}>
        {live ? 'Still checking' : story.state === 'unconfirmed' ? 'Not confirmed' : settled ? 'The steps that matter' : 'Only the steps that matter will be left here'}
      </p>}
      {width > 0 && <div className="versions" style={{ top: floor - 118 }}><Version side="broken" capsule={capsule} run={proof?.broken} /><Version side="fixed" capsule={capsule} run={proof?.fixed} /></div>}
    </div>

    {trail.length > 0 && <div className="scrubber">
      <div className="scrubber-controls">
        <button className="button" onClick={() => { if (playing) { setPlaying(false); return; } if (atEnd) setPosition(0); setPlaying(true); }} disabled={live || trail.length < 2}>{playing ? <Pause size={15} aria-hidden="true" /> : <Play size={15} aria-hidden="true" />}{playing ? 'Pause' : 'Play'}</button>
        <button className="icon-button" aria-label="Previous check" disabled={at === 0} onClick={() => move(at - 1)}><ChevronLeft size={18} /></button>
        <input type="range" min={0} max={end} value={at} onChange={event => move(Number(event.target.value))} aria-label="Check" aria-valuetext={`Check ${at + 1} of ${trail.length}`} />
        <button className="icon-button" aria-label="Next check" disabled={atEnd} onClick={() => move(at + 1)}><ChevronRight size={18} /></button>
      </div>
      <p className="explanation" aria-live={playing || live ? 'off' : 'polite'}><strong>Check {at + 1} of {trail.length}{live ? ' so far' : ''}.</strong> {explainCheck({ trail }, total, at)}</p>
    </div>}
    {reduction && !trail.length && !live && <p className="explanation">Step-by-step history was not recorded for this result. Only its start and end are shown.</p>}
    {trail.length > 0 && <details className="details checks">
      <summary>Read all {trail.length} checks</summary>
      <ol>{trail.map((item, index) => <li key={item.number}><button aria-current={index === at ? 'step' : undefined} onClick={() => move(index)}>{explainCheck({ trail }, total, index)}</button><span className="muted">{(item.ms / 1000).toFixed(item.ms < 1000 ? 2 : 1)} s</span></li>)}</ol>
      {reduction && <p className="muted small">Information sent: {formatBytes(reduction.original_bytes)} before, {formatBytes(reduction.reduced_bytes)} after. Every check started a fresh copy of the app.</p>}
    </details>}
  </section>;
}

function StepBlock({ capsule, block, staying, state, falling, selected, technical, onSelect }: { capsule: Capsule; block: Placed; staying: number; state: string; falling: boolean; selected: string; technical: boolean; onSelect: (id: string) => void }) {
  const first = capsule.actions[block.indexes[0]];
  const count = block.indexes.length;
  const same = block.indexes.every(index => shortLabel(capsule, capsule.actions[index]).replace(' again', '') === shortLabel(capsule, first).replace(' again', ''));
  const number = count === 1 ? `${block.indexes[0] + 1}` : `${block.indexes[0] + 1} to ${block.indexes[count - 1] + 1}`;
  const name = technical ? first.request.path : shortLabel(capsule, first);
  const text = count === 1 ? name : staying > 0 && staying < count ? `${staying} of ${count} kept` : same ? `${name} × ${count}` : `${count} steps`;
  const isSelected = block.indexes.some(index => capsule.actions[index].id === selected);
  const className = `step ${state} ${block.failing ? 'failing' : ''} ${isSelected ? 'selected' : ''}`;
  const face = <><span className="step-number">{number.replace(' to ', '–')}{block.failing && <AlertTriangle size={13} aria-hidden="true" />}</span><span className="step-name">{text}</span></>;
  const meaning = `${state === 'removed' ? ', removed' : state === 'trial' ? ', left out in this check' : state === 'kept' ? ', kept' : ''}${block.failing ? ', the problem appears here' : ''}`;
  return <li className="step-slot" style={{ left: block.x, width: block.width }}>
    {falling && <span className={`falling ${block.failing ? 'failing' : ''}`} aria-hidden="true">{face}</span>}
    {count === 1 ? <button className={className} aria-pressed={isSelected} aria-label={`Step ${number}: ${stepLabel(capsule, first)}${meaning}`} title={`${first.request.method} ${first.request.path}`} onClick={() => onSelect(first.id)}>{face}</button>
      : <Menu className={className} label={`Steps ${number}, ${count} steps${meaning}. Show them`} trigger={face}>
        <ol className="group-list">{block.indexes.map(index => <li key={index}><button onClick={() => onSelect(capsule.actions[index].id)}><span className="step-number">{index + 1}</span>{technical ? `${capsule.actions[index].request.method} ${capsule.actions[index].request.path}` : stepLabel(capsule, capsule.actions[index])}</button></li>)}</ol>
      </Menu>}
  </li>;
}
