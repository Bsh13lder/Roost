import { useState } from "react";
import { Button } from "../../ui/Button";
import { ErrorNotice } from "../ErrorNotice";
import { SuggestedNames } from "./SuggestedNames";
import { NameSheet } from "../privacy/NameSheet";
import { describeError } from "../../api/client";
import { deletePrivateName, type PrivateNameOut } from "../../api/privacy";
import {
  ADD_NAME, PRIVATE_NAMES_EMPTY, PRIVATE_NAMES_NOTE, deleteNameQuestion,
} from "../privacy/constants";

const withName = (list: readonly PrivateNameOut[], saved: PrivateNameOut): readonly PrivateNameOut[] =>
  list.some((n) => n.id === saved.id) ? list.map((n) => (n.id === saved.id ? saved : n)) : [...list, saved];

const detail = (entry: PrivateNameOut): string =>
  [entry.kind === "person" ? "Person" : "Business", ...entry.variants].join(" · ");

// Settings → Privacy → Private names: the people and businesses Roost hides from the AI, each with its other
// spellings. Delete asks first.
export function PrivateNamesList({ names, onChange }: {
  names: readonly PrivateNameOut[]; onChange?: (names: readonly PrivateNameOut[]) => void;
}) {
  const [shown, setShown] = useState<readonly PrivateNameOut[]>(names);
  const [editing, setEditing] = useState<PrivateNameOut | null>(null);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const update = (next: readonly PrivateNameOut[]) => { setShown(next); onChange?.(next); };
  const remove = async (entry: PrivateNameOut) => {
    setError(null);
    if (!window.confirm(deleteNameQuestion(entry.name))) return;
    try {
      await deletePrivateName(entry.id);
      update(shown.filter((n) => n.id !== entry.id));
    } catch (err) {
      setError(describeError(err));
    }
  };
  return (
    <>
      <SuggestedNames onHidden={(saved) => update(withName(shown, saved))} />
      {shown.length === 0 ? <p className="settings-sheet__note">{PRIVATE_NAMES_EMPTY}</p> : (
        <ul className="profile-card settings-sheet__list">
          {shown.map((entry) => (
            <li key={entry.id} className="settings-sheet__item">
              <span className="settings-sheet__item-main">
                <span className="settings-sheet__item-label">{entry.name}</span>
                <span className="settings-sheet__item-detail">{detail(entry)}</span>
                {entry.note ? <span className="settings-sheet__item-detail">{entry.note}</span> : null}
              </span>
              <Button size="sm" variant="secondary" onClick={() => setEditing(entry)}>Edit</Button>
              <Button size="sm" variant="danger" onClick={() => void remove(entry)}>Delete</Button>
            </li>
          ))}
        </ul>
      )}
      {error ? <ErrorNotice message={error} /> : null}
      <Button variant="secondary" onClick={() => setAdding(true)}>{ADD_NAME}</Button>
      <p className="settings-sheet__note">{PRIVATE_NAMES_NOTE}</p>
      <NameSheet open={adding} onOpenChange={setAdding} onSaved={(saved) => update(withName(shown, saved))} />
      <NameSheet open={editing !== null} onOpenChange={(open) => { if (!open) setEditing(null); }} editing={editing}
        onSaved={(saved) => update(withName(shown, saved))} />
    </>
  );
}
