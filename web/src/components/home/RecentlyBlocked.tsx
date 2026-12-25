import { useId } from "react";
import { Link } from "react-router-dom";
import type { BlockedRow } from "../../lib/myTurn";
import { SkipLine, useSkipAnswer } from "../chat/SkipChips";
import { WebMark } from "../chat/WebMark";
import { BLOCKED_TITLE } from "../chat/constants";

interface Props {
  rows: readonly BlockedRow[];
  reload: () => void; // a 409 (answered elsewhere) loads the list again
}

// Recently blocked, under My turn (smart reviewer): every change the reviewer skipped (a routine's, a handoff's or a
// room's), newest first, "<Bot> skipped: <title> · <where>" with the "From a web page" mark and Do it · Always for this
// routine (a routine's own skip only) · Dismiss; the mark only when the skip is `tainted`. A row leaves when its
// skip is answered (the list reloads at once and again on the live routine_skip frame); the words of why a Do it did not run stay under the list, since its row is gone.
export function RecentlyBlocked({ rows, reload }: Props) {
  const titleId = useId();
  const { answer, problem } = useSkipAnswer(reload, reload);
  if (rows.length === 0) return null;
  return (
    <section className="my-turn recently-blocked" aria-labelledby={titleId}>
      <h2 id={titleId} className="my-turn__title">{BLOCKED_TITLE}</h2>
      <ul className="my-turn__list">
        {rows.map((row) => (
          <li key={row.skip.id}>
            <Link className="my-turn__row" to={row.to}>
              <span className="my-turn__mark" aria-hidden="true">?</span>
              <span className="my-turn__text">{row.text}</span>
            </Link>
            {row.skip.tainted ? <WebMark className="my-turn__web" /> : null}
            <ul className="skip-chips__list recently-blocked__chips">
              <SkipLine skip={row.skip} titled={false} onAnswer={answer(row.skip.id)} />
            </ul>
          </li>
        ))}
      </ul>
      {problem ? <p className="reminder-chips__quiet" role="alert">{problem}</p> : null}
    </section>
  );
}
