// Settings → Privacy → Private names: "Found in your chats". The name finder only suggests; a name is hidden when
// you tap Hide (with an optional "Who is this?" note the bot sees), and Don't hide drops the row.
import { useEffect, useState, type FormEvent } from "react";
import { Button } from "../../ui/Button";
import { Input } from "../../ui/Input";
import { ErrorNotice } from "../ErrorNotice";
import { ApiError, describeError } from "../../api/client";
import {
  dismissSuggestion, hideSuggestion, listSuggestions, type NameSuggestion, type PrivateNameOut,
} from "../../api/privacy";
import {
  DONT_HIDE_ACTION, HIDE_ACTION, NOTE_PLACEHOLDER, NOTE_MAX, SUGGESTIONS_TITLE, seenTimes,
} from "../privacy/constants";

function SuggestionRow({ suggestion, onGone, onHidden, onError }: {
  suggestion: NameSuggestion; onGone: (id: string) => void; onHidden: (saved: PrivateNameOut) => void;
  onError: (message: string | null) => void;
}) {
  const [asking, setAsking] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    onError(null);
    try {
      await work();
      onGone(suggestion.id);
    } catch (err) {
      // A suggestion that is gone leaves the list; any other failure keeps the row and says why.
      if (err instanceof ApiError && err.status === 404) {
        onGone(suggestion.id);
        return;
      }
      onError(describeError(err));
      setBusy(false);
    }
  };
  const hide = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => onHidden(await hideSuggestion(suggestion.id, note.trim())));
  };
  return (
    <li className="settings-sheet__item">
      <span className="settings-sheet__item-main">
        <span className="settings-sheet__item-label">{suggestion.name}</span>
        {suggestion.seen > 1 ? <span className="settings-sheet__item-detail">{seenTimes(suggestion.seen)}</span> : null}
        {asking ? (
          <form className="vault-form" onSubmit={hide}>
            <Input type="text" aria-label={NOTE_PLACEHOLDER} placeholder={NOTE_PLACEHOLDER} autoComplete="off" maxLength={NOTE_MAX}
              value={note} disabled={busy} onChange={(event) => setNote(event.target.value)} />
            <Button size="sm" variant="primary" type="submit" disabled={busy}>{HIDE_ACTION}</Button>
          </form>
        ) : null}
      </span>
      {asking ? null : (
        <Button size="sm" variant="primary" disabled={busy} onClick={() => setAsking(true)}>{HIDE_ACTION}</Button>
      )}
      <Button size="sm" variant="secondary" disabled={busy}
        onClick={() => void run(() => dismissSuggestion(suggestion.id))}>{DONT_HIDE_ACTION}</Button>
    </li>
  );
}

export function SuggestedNames({ onHidden }: { onHidden: (saved: PrivateNameOut) => void }) {
  const [rows, setRows] = useState<readonly NameSuggestion[]>([]);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    listSuggestions().then((list) => { if (live) setRows(list); })
      .catch((err: unknown) => { if (live) setError(describeError(err)); });
    return () => { live = false; };
  }, []);
  if (rows.length === 0 && !error) return null;
  return (
    <section>
      <h3 className="settings-sheet__note">{SUGGESTIONS_TITLE}</h3>
      <ul className="profile-card settings-sheet__list">
        {rows.map((row) => (
          <SuggestionRow key={row.id} suggestion={row} onHidden={onHidden} onError={setError}
            onGone={(id) => setRows((current) => current.filter((r) => r.id !== id))} />
        ))}
      </ul>
      {error ? <ErrorNotice message={error} /> : null}
    </section>
  );
}
