import { useState } from "react";
import { undoMailActivity } from "../../api/google";
import { ApiError, describeError } from "../../api/client";
import type { MessageOut } from "../../api/types";
import { UNDO } from "../approvals/constants";
import { mailActivityLine, parseMailActivity } from "../../lib/mailActivity";

// A Gmail change as one quiet line, like the Mac's: Undo runs at once with no card, and its "Undid: …" line arrives
// as a message of its own, so the button just goes. A refusal ("Already undone.") is said in plain words and ends it;
// any other failure is said too, and Undo stays for another try.
export function MailActivityRow({ message }: { message: MessageOut }) {
  const data = parseMailActivity(message.body);
  const [spent, setSpent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const undo = async () => {
    setBusy(true);
    setError(null);
    try {
      await undoMailActivity(message.id);
      setSpent(true);
    } catch (err) {
      setError(describeError(err));
      // A 409 ("Already undone.") is final; Gmail away, a server error or no network may be tried again.
      if (err instanceof ApiError && err.status === 409) setSpent(true);
    } finally {
      setBusy(false);
    }
  };
  const canUndo = data !== null && data.undo !== null && data.action !== "undo" && !spent;
  return (
    <li className="message message--activity message--mac">
      <span className="message__activity-text">{mailActivityLine(message.body)}</span>
      {canUndo ? (
        <button type="button" className="mac-activity__undo" disabled={busy} onClick={() => void undo()}>{UNDO}</button>
      ) : null}
      {error ? <span className="mac-activity__error" role="alert">{error}</span> : null}
    </li>
  );
}
