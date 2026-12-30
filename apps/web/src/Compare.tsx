import { AlertTriangle, CheckCircle2 } from 'lucide-react';
import { friendlyValue, outcomeShort, stepLabel } from './language';
import { firstSplit, type Story } from './story';
import type { Capsule, RecordedAction, ReplayResult } from './types';
import { Code, Tag } from './ui';

function Side({ capsule, action, run, technical }: { capsule: Capsule; action: RecordedAction; run: ReplayResult; technical: boolean }) {
  const response = run.responses[action.id];
  const calls = (run.used?.[action.id] ?? []).map(id => capsule.dependencies.find(item => item.id === id)).filter(item => !!item);
  const recorded = capsule.dependencies.some(item => item.scope === action.id);
  if (!response) return <div className="side"><p className="muted">No answer from this step.</p></div>;
  return <div className="side">
    <p><Tag>{response.status}</Tag></p>
    {technical ? <Code value={response.body} /> : <p>{friendlyValue(response.body)}</p>}
    {run.used && recorded && <p className="muted small">{calls.length ? `Used ${calls.length === 1 ? 'a saved reply' : `${calls.length} saved replies`} from another service` : 'Did not contact another service'}</p>}
  </div>;
}

export function Compare({ story, technical }: { story: Story; technical: boolean }) {
  const { comparison, reduction } = story;
  if (!comparison || !reduction) return <div className="empty"><h2>See where the fix changes things</h2><p>{reduction ? 'Choose “Check the fix” to run the remaining steps against the broken version, then the fixed one. Both runs appear here side by side.' : 'First find the steps that matter. “Check the fix” then runs them against both versions, and both runs appear here side by side.'}</p></div>;
  const { broken, fixed } = comparison;
  const split = firstSplit(reduction.capsule, broken, fixed);
  const identical = broken.outcome === fixed.outcome;
  const verdict = (run: ReplayResult) => <span className={`verdict ${run.outcome}`}>{run.outcome === 'passed' ? <CheckCircle2 size={16} aria-hidden="true" /> : <AlertTriangle size={16} aria-hidden="true" />}{outcomeShort[run.outcome]}</span>;
  let after = false;
  return <section className="compare" aria-label="Broken and fixed runs side by side">
    <div className="compare-row compare-head"><div><h2>Broken version</h2>{verdict(broken)}</div><div><h2>Fixed version</h2>{verdict(fixed)}</div></div>
    <ol>{reduction.capsule.actions.map(action => {
      const here = action.id === split && !identical;
      after ||= here;
      return <li key={action.id} className={after ? 'after-split' : ''}>
        {here && <p className="split-mark">Runs split here</p>}
        <h3>{stepLabel(reduction.capsule, action)}</h3>
        <div className="compare-row"><Side capsule={reduction.capsule} action={action} run={broken} technical={technical} /><Side capsule={reduction.capsule} action={action} run={fixed} technical={technical} /></div>
      </li>;
    })}</ol>
    <p className="muted small">Times and generated IDs can differ between runs. Only a different status, set of fields or outside call counts as a split.</p>
  </section>;
}
