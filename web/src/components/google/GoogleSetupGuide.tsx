import { useState, type FormEvent } from "react";
import { putGoogleApp, type GoogleAppOut } from "../../api/google";
import { describeError } from "../../api/client";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Field";
import { Input } from "../../ui/Input";
import { ErrorNotice } from "../ErrorNotice";
import { GoogleStepCard } from "./GoogleStepCard";
import {
  BAD_FIRST_CODE, CODES_SAVED, DONE_STORAGE_KEY, FIRST_CODE, FIRST_CODE_HINT, GOOGLE_CLIENT_ID_RE, GOOGLE_STEPS,
  GUIDE_LEAD, SAVE_CODES, SECOND_CODE,
} from "./constants";

type DoneSet = ReadonlySet<string>;

function readDone(): DoneSet {
  try {
    const raw: unknown = JSON.parse(window.localStorage.getItem(DONE_STORAGE_KEY) ?? "[]");
    return new Set(Array.isArray(raw) ? raw.filter((id): id is string => typeof id === "string") : []);
  } catch (error) {
    console.warn("This browser keeps no site data here: the Done ticks start empty.", error);
    return new Set();
  }
}

function writeDone(done: DoneSet): void {
  try {
    window.localStorage.setItem(DONE_STORAGE_KEY, JSON.stringify([...done]));
  } catch (error) {
    console.warn("Could not remember the Done ticks.", error);
  }
}

// The Done ticks, kept in this browser so a step done before a reload stays done.
function useDoneTicks() {
  const [done, setDone] = useState<DoneSet>(readDone);
  const mark = (id: string, on: boolean) => {
    const next = new Set(done);
    if (on) next.add(id);
    else next.delete(id);
    writeDone(next);
    setDone(next);
  };
  return { done, mark };
}

// Step 5's two fields: the first code's shape is checked as it is typed, the second is write-only.
function CodesForm({ saved, onSaved }: { saved: boolean; onSaved: (app: GoogleAppOut) => void }) {
  const [first, setFirst] = useState("");
  const [second, setSecond] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const clientId = first.trim();
  const badShape = clientId !== "" && !GOOGLE_CLIENT_ID_RE.test(clientId);
  const ready = GOOGLE_CLIENT_ID_RE.test(clientId) && second.trim() !== "";
  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (!ready) return;
    setBusy(true);
    setError(null);
    try {
      const answer = await putGoogleApp({ client_id: clientId, client_secret: second.trim() });
      setSecond("");
      onSaved(answer.app);
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className="google-codes" onSubmit={(event) => void save(event)}>
      <Field label={FIRST_CODE} hint={FIRST_CODE_HINT} error={badShape ? BAD_FIRST_CODE : null}>
        <Input value={first} onChange={(event) => setFirst(event.target.value)} autoComplete="off" spellCheck={false} />
      </Field>
      <Field label={SECOND_CODE}>
        <Input type="password" value={second} onChange={(event) => setSecond(event.target.value)} autoComplete="off" />
      </Field>
      {error ? <ErrorNotice message={error} /> : null}
      {saved ? <p className="google-codes__saved" role="status">{CODES_SAVED}</p> : null}
      <Button type="submit" variant="primary" disabled={!ready} loading={busy}>{SAVE_CODES}</Button>
    </form>
  );
}

export interface GoogleSetupGuideProps {
  saved: boolean; // the two codes are saved (step 5 says so, Sign in can go)
  onSaved: (app: GoogleAppOut) => void;
}

// The guided setup (shown while Roost has no Google app): six cards, one per Google page, each with Open, a
// drawing of what to press and a Done tick; step 5 takes the two codes.
export function GoogleSetupGuide({ saved, onSaved }: GoogleSetupGuideProps) {
  const { done, mark } = useDoneTicks();
  return (
    <section className="google-guide">
      <p className="settings-sheet__note">{GUIDE_LEAD}</p>
      <ol className="google-guide__steps">
        {GOOGLE_STEPS.map((step, i) => (
          <GoogleStepCard key={step.id} step={step} number={i + 1} done={done.has(step.id)}
            onDone={(on) => mark(step.id, on)}>
            {step.id === "codes" ? <CodesForm saved={saved} onSaved={onSaved} /> : null}
          </GoogleStepCard>
        ))}
      </ol>
    </section>
  );
}
