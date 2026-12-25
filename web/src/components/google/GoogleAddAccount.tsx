import { useState, type FormEvent } from "react";
import { connectGoogle, goToGoogle } from "../../api/google";
import { describeError } from "../../api/client";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Field";
import { Input } from "../../ui/Input";
import { Switch } from "../../ui/Switch";
import { ErrorNotice } from "../ErrorNotice";
import {
  ADD_TITLE, LET_DRIVE, LET_GMAIL, MAIN_BOT_NOTE, NAME_HINT, NAME_LABEL, PICK_ONE, SAVE_CODES_FIRST, SIGN_IN,
} from "./constants";

// Add an account: what Roost may do (both on), an optional name, then Google's own sign-in page in this tab. It
// waits for the app's two codes while the guide is still being followed.
export function GoogleAddAccount({ ready }: { ready: boolean }) {
  const [gmail, setGmail] = useState(true);
  const [drive, setDrive] = useState(true);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const picked = gmail || drive;
  const signIn = async (event: FormEvent) => {
    event.preventDefault();
    if (!ready || !picked) return;
    setBusy(true);
    setError(null);
    try {
      const trimmed = name.trim();
      const { url } = await connectGoogle({ ...(trimmed ? { name: trimmed } : {}), gmail, drive });
      goToGoogle(url);
    } catch (err) {
      setError(describeError(err));
      setBusy(false);
    }
  };
  return (
    <form className="google-add" onSubmit={(event) => void signIn(event)} aria-label={ADD_TITLE}>
      <h3 className="google-add__title">{ADD_TITLE}</h3>
      <Switch checked={gmail} onChange={setGmail}>{LET_GMAIL}</Switch>
      <Switch checked={drive} onChange={setDrive}>{LET_DRIVE}</Switch>
      <Field label={NAME_LABEL} hint={NAME_HINT} optional>
        <Input value={name} onChange={(event) => setName(event.target.value)} />
      </Field>
      {!ready ? <p className="settings-sheet__note">{SAVE_CODES_FIRST}</p> : null}
      {ready && !picked ? <p className="settings-sheet__note">{PICK_ONE}</p> : null}
      {error ? <ErrorNotice message={error} /> : null}
      <Button type="submit" variant="primary" disabled={!ready || !picked} loading={busy}>{SIGN_IN}</Button>
      <p className="settings-sheet__note">{MAIN_BOT_NOTE}</p>
    </form>
  );
}
