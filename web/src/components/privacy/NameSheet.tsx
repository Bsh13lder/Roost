// The Add / Edit a private name sheet, shared by Settings and the chat's Hide a name…: kind, name, and other
// spellings as comma-separated words. A wrong answer from the server shows under the form.
import { useState, type FormEvent } from "react";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Field";
import { Input } from "../../ui/Input";
import { Select } from "../../ui/Select";
import { Sheet } from "../../ui/Sheet";
import { ErrorNotice } from "../ErrorNotice";
import { describeError } from "../../api/client";
import { addPrivateName, editPrivateName, type NameKind, type PrivateNameOut } from "../../api/privacy";
import {
  ADD_NAME, EDIT_NAME, KIND_LABEL, KIND_OPTIONS, NAME_LABEL, NAME_MAX, NOTE_HINT, NOTE_LABEL, NOTE_MAX, VARIANTS_HINT, VARIANTS_LABEL,
  parseVariants,
} from "./constants";

export interface NameSheetProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  editing?: PrivateNameOut | null;
  initialName?: string;
  initialKind?: NameKind;
  onSaved: (name: PrivateNameOut) => void;
}

export function NameSheet({ open, onOpenChange, ...rest }: NameSheetProps) {
  const title = rest.editing ? EDIT_NAME : ADD_NAME;
  return (
    <Sheet open={open} onOpenChange={onOpenChange} title={title}>
      {open ? <NameForm {...rest} onDone={() => onOpenChange(false)} /> : null}
    </Sheet>
  );
}

function NameForm({ editing, initialName = "", initialKind = "person", onSaved, onDone }:
  Omit<NameSheetProps, "open" | "onOpenChange"> & { onDone: () => void }) {
  const [kind, setKind] = useState<NameKind>(editing?.kind ?? initialKind);
  const [name, setName] = useState(editing?.name ?? initialName);
  const [variants, setVariants] = useState(editing ? editing.variants.join(", ") : "");
  const [note, setNote] = useState(editing?.note ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    setError(null);
    const body = { kind, name: name.trim(), variants: parseVariants(variants), note: note.trim() };
    try {
      onSaved(editing ? await editPrivateName(editing.id, body) : await addPrivateName(body));
      onDone();
    } catch (err) {
      setError(describeError(err));
      setBusy(false);
    }
  };
  return (
    <form className="vault-form" onSubmit={(event) => void submit(event)}>
      <Field label={KIND_LABEL}>
        <Select<NameKind> value={kind} onChange={setKind} options={KIND_OPTIONS} disabled={busy} />
      </Field>
      <Field label={NAME_LABEL}>
        <Input type="text" autoComplete="off" spellCheck={false} maxLength={NAME_MAX} value={name} disabled={busy}
          onChange={(event) => setName(event.target.value)} />
      </Field>
      <Field label={VARIANTS_LABEL} hint={VARIANTS_HINT} optional>
        <Input type="text" autoComplete="off" spellCheck={false} value={variants} disabled={busy}
          onChange={(event) => setVariants(event.target.value)} />
      </Field>
      <Field label={NOTE_LABEL} hint={NOTE_HINT} optional>
        <Input type="text" autoComplete="off" maxLength={NOTE_MAX} value={note} disabled={busy}
          onChange={(event) => setNote(event.target.value)} />
      </Field>
      {error ? <ErrorNotice message={error} /> : null}
      <div className="vault-form__actions">
        <Button variant="ghost" type="button" onClick={onDone}>Cancel</Button>
        <Button variant="primary" type="submit" disabled={busy || !name.trim()}>Save</Button>
      </div>
    </form>
  );
}
