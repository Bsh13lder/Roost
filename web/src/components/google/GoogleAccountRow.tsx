import { useState, type FormEvent } from "react";
import {
  connectGoogle, deleteGoogleAccount, goToGoogle, patchGoogleAccount, type GoogleAccountOut,
} from "../../api/google";
import { describeError } from "../../api/client";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Field";
import { Input } from "../../ui/Input";
import { ErrorNotice } from "../ErrorNotice";
import {
  CANCEL, CONNECTED, DISCONNECT, DRIVE_CHIP, GMAIL_CHIP, KEEP_IT, NAME_LABEL, RENAME, SAVE, SIGN_IN_AGAIN,
  WHICH_BOTS, YES_DISCONNECT, disconnectQuestion, signInAgainIn,
} from "./constants";

export interface PickableBot {
  id: string;
  name: string;
  is_primary: boolean;
}

type Tone = "ok" | "soon" | "out";
type Open = "none" | "rename" | "bots" | "disconnect";

function statusOf(account: GoogleAccountOut): { tone: Tone; text: string } {
  if (account.state === "expired") return { tone: "out", text: SIGN_IN_AGAIN };
  if (account.sign_in_again_in_days !== null) return { tone: "soon", text: signInAgainIn(account.sign_in_again_in_days) };
  return { tone: "ok", text: CONNECTED };
}

// Runs one change and keeps its plain-sentence refusal.
function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, run };
}

function RenameForm({ account, busy, onSave, onCancel }: {
  account: GoogleAccountOut; busy: boolean; onSave: (name: string) => void; onCancel: () => void;
}) {
  const [name, setName] = useState(account.name);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (name.trim()) onSave(name.trim());
  };
  return (
    <form className="google-account__form" onSubmit={submit}>
      <Field label={NAME_LABEL}><Input value={name} onChange={(event) => setName(event.target.value)} /></Field>
      <span className="google-account__buttons">
        <Button type="submit" size="sm" variant="primary" disabled={!name.trim()} loading={busy}>{SAVE}</Button>
        <Button size="sm" variant="ghost" onClick={onCancel}>{CANCEL}</Button>
      </span>
    </form>
  );
}

function BotPicks({ bots, picked, busy, onPick }: {
  bots: readonly PickableBot[]; picked: readonly string[]; busy: boolean; onPick: (ids: string[]) => void;
}) {
  const ordered = [...bots].sort((a, b) => Number(b.is_primary) - Number(a.is_primary));
  const toggle = (id: string, on: boolean) =>
    onPick(on ? [...picked.filter((p) => p !== id), id] : picked.filter((p) => p !== id));
  return (
    <div className="google-account__bots" role="group" aria-label={WHICH_BOTS}>
      {ordered.map((bot) => (
        <label key={bot.id} className="google-account__bot">
          <input type="checkbox" checked={picked.includes(bot.id)} disabled={busy}
            onChange={(event) => toggle(bot.id, event.target.checked)} />
          <span>{bot.name}</span>
        </label>
      ))}
    </div>
  );
}

export interface GoogleAccountRowProps {
  account: GoogleAccountOut;
  bots: readonly PickableBot[];
  phone: boolean; // signing in works only on the Mac
  onChanged: (account: GoogleAccountOut) => void;
  onRemoved: (id: string) => void;
}

// One Google account: its name and address, Gmail · Drive, a calm status dot, and Sign in again, Rename, Which
// bots and Disconnect (which asks here in the sheet, never in a browser dialog).
export function GoogleAccountRow({ account, bots, phone, onChanged, onRemoved }: GoogleAccountRowProps) {
  const [open, setOpen] = useState<Open>("none");
  const { busy, error, run } = useAction();
  const status = statusOf(account);
  const toggle = (next: Open) => setOpen((now) => (now === next ? "none" : next));
  const signInAgain = () => run(async () => {
    const { url } = await connectGoogle({ account_id: account.id, gmail: account.gmail, drive: account.drive });
    goToGoogle(url);
  });
  const patch = (body: { name?: string; bot_ids?: string[] }, close: boolean) => run(async () => {
    onChanged(await patchGoogleAccount(account.id, body));
    if (close) setOpen("none");
  });
  const disconnect = () => run(async () => {
    await deleteGoogleAccount(account.id);
    onRemoved(account.id);
  });
  return (
    <li className="google-account" aria-label={account.name}>
      <div className="google-account__main">
        <span className="google-account__name">{account.name}</span>
        <span className="google-account__email">{account.email}</span>
        <span className="google-account__chips">
          {account.gmail ? <span className="google-account__chip">{GMAIL_CHIP}</span> : null}
          {account.drive ? <span className="google-account__chip">{DRIVE_CHIP}</span> : null}
        </span>
        <span className="google-account__status">
          <span className={`google-account__dot google-account__dot--${status.tone}`} aria-hidden="true" />
          {status.text}
        </span>
      </div>
      <div className="google-account__actions">
        {status.tone !== "ok" && !phone ? (
          <Button size="sm" variant="primary" loading={busy} onClick={() => void signInAgain()}>{SIGN_IN_AGAIN}</Button>
        ) : null}
        <Button size="sm" variant="ghost" aria-expanded={open === "rename"} onClick={() => toggle("rename")}>{RENAME}</Button>
        <Button size="sm" variant="ghost" aria-expanded={open === "bots"} onClick={() => toggle("bots")}>{WHICH_BOTS}</Button>
        <Button size="sm" variant="ghost" onClick={() => toggle("disconnect")}>{DISCONNECT}</Button>
      </div>
      {open === "rename" ? (
        <RenameForm account={account} busy={busy} onSave={(name) => void patch({ name }, true)}
          onCancel={() => setOpen("none")} />
      ) : null}
      {open === "bots" ? (
        <BotPicks bots={bots} picked={account.bot_ids} busy={busy} onPick={(ids) => void patch({ bot_ids: ids }, false)} />
      ) : null}
      {open === "disconnect" ? (
        <div className="google-account__confirm" role="group" aria-label={DISCONNECT}>
          <p className="google-account__question">{disconnectQuestion(account.name)}</p>
          <span className="google-account__buttons">
            <Button size="sm" variant="danger" loading={busy} onClick={() => void disconnect()}>{YES_DISCONNECT}</Button>
            <Button size="sm" variant="ghost" onClick={() => setOpen("none")}>{KEEP_IT}</Button>
          </span>
        </div>
      ) : null}
      {error ? <ErrorNotice message={error} /> : null}
    </li>
  );
}
