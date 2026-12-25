// web/src/components/SecretField.tsx — the Sign-in card's masked field (B3, owner decision 2026-10-23).
// You type your password or code here; Send hands it to the server, which types it straight into the box on the
// bot's own computer. The value lives only in this field's own state, never in a store, a log or the URL, and the
// field empties the moment you send it, whatever the answer. A password has Save in Vault (on by default; Vault:
// passwords, 2026-11-08): the server then keeps it sealed for this site. A one-time code is never saved.
// Owner, 2026-12-01: a password card whose form also has an email or user-name box shows that box above it, and
// the name goes into the page's box first; it is kept only in this field's state, and stays there for a retry.
// Owner, 2026-12-03: a password card has Keep me signed in (on by default); Roost ticks the form's own box to match.
import { useState, type FormEvent } from "react";
import type { NameFieldKind, SecretFieldKind } from "../api/types";
import { SAVE_IN_VAULT } from "./vault/constants";

export const SECRET_MAX_CHARS = 256; // the server's SECRET_VALUE_MAX_CHARS
export const NAME_MAX_CHARS = 254; // the server's VAULT_USERNAME_MAX_CHARS

const NAME_WORDS: Record<NameFieldKind, string> = { email: "email", username: "user name" };

export function secretExplanation(host: string, kind: SecretFieldKind, botName: string,
  nameField: NameFieldKind | null = null): string {
  if (nameField) {
    return `Type your ${host} ${NAME_WORDS[nameField]} and ${kind}; they go straight into the boxes on `
      + `${botName}'s computer. The bot never sees them.`;
  }
  return `Type your ${host} ${kind}; it goes straight into the box on ${botName}'s computer. The bot never sees it.`;
}

export function SecretField({ host, kind, nameField = null, busy, onSend }: {
  host: string; kind: SecretFieldKind; nameField?: NameFieldKind | null; busy: boolean;
  onSend: (value: string, save: boolean, name: string, keep: boolean | null) => Promise<void>;
}) {
  const [value, setValue] = useState("");
  const [name, setName] = useState("");
  const [save, setSave] = useState(true);
  const [keep, setKeep] = useState(true);
  const savable = kind === "password";
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const typed = value;
    const typedName = nameField ? name.trim() : "";
    setValue(""); // the password goes at once; the name stays for a retry (the card folds when it clears)
    if (typed) void onSend(typed, savable && save, typedName, savable ? keep : null);
  };
  return (
    <form className="secret-field" onSubmit={submit}>
      {nameField ? (
        <input className="field secret-field__input secret-field__name" type={nameField === "email" ? "email" : "text"}
          autoComplete="off" spellCheck={false} maxLength={NAME_MAX_CHARS}
          aria-label={`Your ${host} ${NAME_WORDS[nameField]}`} placeholder={nameField === "email" ? "Email" : "User name"}
          value={name} disabled={busy} onChange={(event) => setName(event.target.value)} />
      ) : null}
      <input className="field secret-field__input" type="password" autoComplete="off" spellCheck={false}
        maxLength={SECRET_MAX_CHARS} aria-label={`Your ${host} ${kind}`} placeholder={kind === "code" ? "Code" : "Password"}
        value={value} disabled={busy}
        onChange={(event) => setValue(event.target.value)} />
      <button type="submit" className="btn btn--primary btn--small" disabled={busy || !value}>Send</button>
      {savable ? (
        <label className="secret-field__save">
          <input type="checkbox" checked={save} disabled={busy} onChange={(event) => setSave(event.target.checked)} />
          {SAVE_IN_VAULT}
        </label>
      ) : null}
      {savable ? (
        <label className="secret-field__save">
          <input type="checkbox" checked={keep} disabled={busy} onChange={(event) => setKeep(event.target.checked)} />
          Keep me signed in
        </label>
      ) : null}
    </form>
  );
}
