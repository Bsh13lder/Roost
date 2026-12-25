import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Button } from "../../ui/Button";
import { ApiError, describeError } from "../../api/client";
import * as reviewApi from "../../api/routineReview";
import type { AllowanceOut } from "../../api/routineReview";
import { useLiveState } from "../../hooks/useLiveStore";
import { ErrorNotice } from "../ErrorNotice";

function AllowanceLine({ allowance, onRemove }: { allowance: AllowanceOut; onRemove: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const remove = async () => { setBusy(true); try { await onRemove(); } finally { setBusy(false); } };
  return (
    <li className="standing__item">
      <span className="standing__words">{allowance.words}</span>
      <Button size="sm" variant="ghost" loading={busy} onClick={() => void remove()}>Remove</Button>
    </li>
  );
}

// A routine's allowances (smart reviewer): each "Always for this routine" you gave on a skipped change, in Roost's
// own words ("Allowed by you: delete a task"), with Remove. The reviewer still checks every change they cover.
// Hidden while the routine has none; it reloads on routines_changed (a new Always or a Remove elsewhere).
export function Allowances({ routineId }: { routineId: string }) {
  const headId = useId();
  const version = useLiveState().routineVersion?.routines ?? 0;
  const [allowances, setAllowances] = useState<readonly AllowanceOut[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const latest = useRef(0);
  const load = useCallback(() => {
    const ticket = ++latest.current;
    reviewApi.listAllowances(routineId)
      .then((found) => { if (ticket === latest.current) { setAllowances(found); setLoadError(null); } })
      .catch((err: unknown) => { if (ticket === latest.current) setLoadError(describeError(err)); });
  }, [routineId]);
  useEffect(() => load(), [load, version]);

  const remove = async (allowance: AllowanceOut) => {
    setError(null);
    const drop = () => setAllowances((now) => (now ?? []).filter((one) => one.id !== allowance.id));
    try {
      await reviewApi.removeAllowance(routineId, allowance.id);
      drop();
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 404)) { setError(describeError(err)); return; }
      drop();   // already gone (removed elsewhere): no error, just read the list again
      load();
    }
  };
  if (!loadError && !error && (allowances ?? []).length === 0) return null;
  return (
    <section className="standing" aria-labelledby={headId}>
      <h4 className="standing__title" id={headId}>Allowed by you</h4>
      <p className="standing__hint">Changes you said Always to. The bot's model still checks each one against this routine.</p>
      {loadError ? <ErrorNotice message={loadError} onRetry={load} /> : null}
      <ul className="standing__list">
        {(allowances ?? []).map((a) => <AllowanceLine key={a.id} allowance={a} onRemove={() => remove(a)} />)}
      </ul>
      {error ? <p className="standing__error" role="alert">{error}</p> : null}
    </section>
  );
}
