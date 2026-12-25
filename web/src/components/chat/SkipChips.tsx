import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, describeError } from "../../api/client";
import * as reviewApi from "../../api/routineReview";
import type { SkipAnswer, SkipOut } from "../../api/routineReview";
import type { ApprovalRowOut } from "../../api/types";
import { useLiveState } from "../../hooks/useLiveStore";
import { useOptionalToast } from "../../ui/Toast";
import {
  SKIP_ALWAYS, SKIP_DISMISS, SKIP_DO, SKIP_DRAFT_KEY, SKIP_DRAFTS_CUT_KEY, SKIP_STATE_WORDS, SKIP_UNREADABLE,
  SKIPS_LABEL,
} from "./constants";
import { WebMark } from "./WebMark";

const CLOSED = 409;
const UNREADABLE = 422;

type Answer = (id: string) => Promise<SkipAnswer>;
const dismissed = (id: string): Promise<SkipAnswer> => reviewApi.dismissSkip(id).then((skip) => ({ skip, text: "" }));

// The Report's skips as the server last said, each replaced by a newer live routine_skip frame (another screen's
// answer). Only the newest load may answer.
function useSkips(skipIds: readonly string[]) {
  const live = useLiveState().routineSkips;
  const [loaded, setLoaded] = useState<readonly SkipOut[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const latest = useRef(0);
  const key = skipIds.join(",");
  const reload = useCallback(() => {
    const ticket = ++latest.current;
    reviewApi.skipsByIds(key.split(",").filter(Boolean))
      .then((found) => { if (ticket === latest.current) { setLoaded(found); setError(null); } })
      .catch((err: unknown) => { if (ticket === latest.current) setError(describeError(err)); });
  }, [key]);
  useEffect(() => reload(), [reload]);
  const answered = (skip: SkipOut) =>
    setLoaded((now) => (now ?? []).map((one) => (one.id === skip.id ? skip : one)));
  const skips = (loaded ?? []).map((skip) => live?.[skip.id] ?? skip);
  return { skips, error, reload, answered };
}

// What a skipped click would send if you said Do it: each box's text under its label, and the "Not shown" row when
// it would also send text no card showed (the server then says `can_do: false`). Plain text, never markup.
const sends = (row: ApprovalRowOut) =>
  row.key === SKIP_DRAFT_KEY || row.key.startsWith(`${SKIP_DRAFT_KEY}_`) || row.key === SKIP_DRAFTS_CUT_KEY;

function SkipSends({ rows }: { rows: readonly ApprovalRowOut[] }) {
  const shown = rows.filter(sends);
  if (shown.length === 0) return null;
  return (
    <span className="skip-chips__sends">
      {shown.map((row) => (
        <span key={row.key} className="skip-chips__send">
          <span className="skip-chips__send-label">{`${row.label}:`}</span> <span>{row.value}</span>
        </span>
      ))}
    </span>
  );
}

export interface SkipLineProps {
  skip: SkipOut;
  titled: boolean;
  onAnswer: (answer: Answer) => Promise<void>;
}

export function SkipLine({ skip, titled, onAnswer }: SkipLineProps) {
  const [busy, setBusy] = useState(false);
  const run = (answer: Answer) => { setBusy(true); void onAnswer(answer).finally(() => setBusy(false)); };
  const chip = (label: string, answer: Answer) => (
    <button type="button" className="reminder-chip" disabled={busy} onClick={() => run(answer)}>{label}</button>
  );
  const said = skip.state === "open" ? null : SKIP_STATE_WORDS[skip.state];
  return (
    <li className="skip-chips__item">
      {titled ? <span className="skip-chips__title">{skip.title}</span> : null}
      <SkipSends rows={skip.rows} />
      {said ? <span className="reminder-chips__said" role="status">{said}</span> : (
        <span className="reminder-chips" role="group" aria-label={`Answer: ${skip.title}`}>
          {skip.can_do ? chip(SKIP_DO, reviewApi.doSkip) : null}
          {skip.can_do && skip.may_allow ? chip(SKIP_ALWAYS, reviewApi.allowSkip) : null}
          {chip(SKIP_DISMISS, dismissed)}
        </span>
      )}
    </li>
  );
}

// Under a routine's Report (smart reviewer): each change the reviewer skipped, with Do it · Always for this routine ·
// Dismiss as small chips like a reminder's (Always only when the server's `may_allow` says so: a routine's own skip;
// only Dismiss when `can_do` is false), what a skipped click would send, and the "From a web page" mark (a skip's words come from a run that read
// outside content). An answered skip keeps a quiet word. A 409 (answered elsewhere) loads them again; a 422 says
// Roost can't read the stored change, so only Dismiss helps. `titled={false}`: the line above already names it.
// Answers one skip: a 409 (answered elsewhere, a Send that can't run, or no room for another Always) loads again and
// says the server's words, an unreadable one (422) says so, any other failure its words;
// when Do it or Always ran but says why it did not (`text`), those words show too. `onAnswered` gets the skip as it ended.
export function useSkipAnswer(onAnswered: (skip: SkipOut) => void, reload: () => void) {
  const toast = useOptionalToast();
  const [problem, setProblem] = useState<string | null>(null);
  const say = (words: string) => { if (toast) toast.show(words, { tone: "danger" }); else setProblem(words); };
  const answer = (id: string) => async (send: Answer) => {
    setProblem(null);
    try {
      const done = await send(id);
      onAnswered(done.skip);
      if (done.text) say(done.text);
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === CLOSED) {   // answered elsewhere, or Always has no room: say why
        reload();
        return say(describeError(err));
      }
      say(err instanceof ApiError && err.status === UNREADABLE ? SKIP_UNREADABLE : describeError(err));
    }
  };
  return { answer, problem };
}

export function SkipChips({ skipIds, titled = true }: { skipIds: readonly string[]; titled?: boolean }) {
  const { skips, error, reload, answered } = useSkips(skipIds);
  const { answer, problem } = useSkipAnswer(answered, reload);
  if (skips.length === 0 && !error) return null;
  return (
    <div className="skip-chips" role="group" aria-label={SKIPS_LABEL}>
      <ul className="skip-chips__list">
        {skips.map((skip) => <SkipLine key={skip.id} skip={skip} titled={titled} onAnswer={answer(skip.id)} />)}
      </ul>
      <WebMark className="skip-chips__mark" />
      {error ? <p className="reminder-chips__quiet" role="alert">{error}</p> : null}
      {problem ? <p className="reminder-chips__quiet" role="alert">{problem}</p> : null}
    </div>
  );
}
