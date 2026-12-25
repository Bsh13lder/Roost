import { useId, type ReactNode } from "react";
import { useCopy } from "../../hooks/useCopy";
import { CLICK_WORD, COPIED, COPY, DONE, FILL_WORD, OPEN, type GoogleStep, type StepHint } from "./constants";

function CopyButton({ value }: { value: string }) {
  const { state, copy } = useCopy();
  return (
    <button type="button" className="google-step__copy" aria-label={`${COPY} ${value}`} onClick={() => copy(value)}>
      {state === "copied" ? COPIED : COPY}
    </button>
  );
}

function Fill({ hint }: { hint: StepHint }) {
  return (
    <span className="google-step__fill">
      <span className="google-step__fill-label">{hint.label}</span>
      {hint.value ? <span className="google-step__fill-value">{hint.value}</span> : null}
      {hint.copy && hint.value ? <CopyButton value={hint.value} /> : null}
    </span>
  );
}

// A drawing of what Google's page holds: its boxes with what goes in them, then its buttons, drawn as buttons.
function Hint({ step }: { step: GoogleStep }) {
  return (
    <div className="google-step__hint">
      {step.fills.length > 0 ? (
        <div className="google-step__fills">
          <span className="google-step__hint-word">{FILL_WORD}</span>
          {step.fills.map((hint) => <Fill key={hint.label} hint={hint} />)}
        </div>
      ) : null}
      <div className="google-step__clicks">
        <span className="google-step__hint-word">{CLICK_WORD}</span>
        {step.clicks.map((label, i) => (
          <span key={label} className="google-step__press-wrap">
            {i > 0 ? <span className="google-step__then" aria-hidden="true">›</span> : null}
            <span className="google-step__press">{label}</span>
          </span>
        ))}
      </div>
    </div>
  );
}

export interface GoogleStepCardProps {
  step: GoogleStep;
  number: number;
  done: boolean;
  onDone: (done: boolean) => void;
  children?: ReactNode; // the codes step's two fields
}

// One step of the setup guide: its number and title, a Done tick, what to do in words and as a drawing, and an
// Open button to the exact Google page in a new tab.
export function GoogleStepCard({ step, number, done, onDone, children }: GoogleStepCardProps) {
  const titleId = useId();
  return (
    <li className={`google-step${done ? " google-step--done" : ""}`} aria-labelledby={titleId}>
      <div className="google-step__head">
        <span className="google-step__number" aria-hidden="true">{number}</span>
        <h3 id={titleId} className="google-step__title">{step.title}</h3>
        <label className="google-step__done">
          <input type="checkbox" checked={done} onChange={(event) => onDone(event.target.checked)} />
          <span>{DONE}</span>
        </label>
      </div>
      {step.lines.map((line) => <p key={line} className="google-step__line">{line}</p>)}
      <Hint step={step} />
      <a className="btn btn--secondary btn--sm google-step__open" href={step.url} target="_blank" rel="noopener noreferrer">
        {OPEN}<span className="sr-only">{` ${step.title} on Google`}</span>
      </a>
      {children}
    </li>
  );
}
