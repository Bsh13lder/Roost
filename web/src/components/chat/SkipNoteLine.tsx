import type { MessageOut } from "../../api/types";
import { SkipChips } from "./SkipChips";

interface SkipNote {
  skip_id: string;
  text: string;
}

export function parseSkipNote(body: string): SkipNote | null {
  try {
    const data: unknown = JSON.parse(body);
    if (typeof data !== "object" || data === null) return null;
    const { skip_id: skipId, text } = data as Record<string, unknown>;
    return typeof skipId === "string" && skipId && typeof text === "string" ? { skip_id: skipId, text } : null;
  } catch {
    return null;
  }
}

// A handoff's or room's change the reviewer didn't run (smart reviewer 2, step 5): "Helper didn't run this, since it
// didn't fit what you asked: …", the server's words, then its skip's Do it · Dismiss (and Always only when the server
// says `may_allow`) with the "From a web page" mark, loaded by the skip's id and kept live by routine_skip frames.
export function SkipNoteLine({ message }: { message: MessageOut }) {
  const note = parseSkipNote(message.body);
  if (!note) return <li className="message message--activity">{message.body}</li>;
  return (
    <li className="message message--activity message--skip-note" data-message-id={message.id}>
      <span className="message__activity-text">{note.text}</span>
      <SkipChips skipIds={[note.skip_id]} titled={false} />
    </li>
  );
}
