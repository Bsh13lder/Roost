// The Add a certificate sheet (Vault: certificates C1, docs/plans/2026-12-03-roost-vault-certificates.md), opened
// from Settings. The file is read in the browser as base64 and posted once with its password to
// /api/vault/certificates. The password lives only in the form's own state: it is emptied the moment Add is pressed,
// whatever the answer, and goes when the sheet closes. It is never logged or kept anywhere else.
import { useState, type ChangeEvent, type FormEvent } from "react";
import { Button } from "../../ui/Button";
import { Field } from "../../ui/Field";
import { Input } from "../../ui/Input";
import { Sheet } from "../../ui/Sheet";
import { useOptionalToast } from "../../ui/Toast";
import { ErrorNotice } from "../ErrorNotice";
import { describeError } from "../../api/client";
import { addVaultCertificate, type VaultCertificateOut } from "../../api/vaultCertificates";
import {
  ADD_CERTIFICATE_DESCRIPTION, ADD_CERTIFICATE_TITLE, CERT_ACCEPT, CERT_ADDED_TOAST, CERT_FILE_LABEL,
  CERT_FILE_TOO_BIG, CERT_FILE_UNREADABLE, CERT_LABEL_LABEL, CERT_PASSWORD_LABEL, CERT_SITES_HINT, CERT_SITES_LABEL,
  DEFAULT_CERT_LABEL, DEFAULT_CERT_SITES, VAULT_CERT_FILE_MAX_BYTES, VAULT_CERT_LABEL_MAX, VAULT_CERT_PASSWORD_MAX,
  parseSites, readFileBase64,
} from "./certificateConstants";

export interface AddCertificateSheetProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onAdded?: (certificate: VaultCertificateOut) => void;
}

export function AddCertificateSheet({ open, onOpenChange, onAdded }: AddCertificateSheetProps) {
  return (
    <Sheet open={open} onOpenChange={onOpenChange} title={ADD_CERTIFICATE_TITLE}
      description={ADD_CERTIFICATE_DESCRIPTION}>
      {open ? <AddCertificateForm onDone={() => onOpenChange(false)} onAdded={onAdded} /> : null}
    </Sheet>
  );
}

// The chosen file as base64, or a friendly line when it is too big or can't be read.
async function chosenFile(file: File): Promise<{ b64: string } | { error: string }> {
  if (file.size > VAULT_CERT_FILE_MAX_BYTES) return { error: CERT_FILE_TOO_BIG };
  try {
    return { b64: await readFileBase64(file) };
  } catch (err) {
    console.warn("The certificate file could not be read.", err instanceof Error ? err.name : "unknown");
    return { error: CERT_FILE_UNREADABLE };
  }
}

function AddCertificateForm({ onDone, onAdded }: {
  onDone: () => void; onAdded?: (certificate: VaultCertificateOut) => void;
}) {
  const toast = useOptionalToast();
  const [fileB64, setFileB64] = useState("");
  const [password, setPassword] = useState("");
  const [label, setLabel] = useState(DEFAULT_CERT_LABEL);
  const [sitesText, setSitesText] = useState(DEFAULT_CERT_SITES);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const sites = parseSites(sitesText);
  const pick = async (event: ChangeEvent<HTMLInputElement>) => {
    setFileB64("");
    setError(null);
    const file = event.target.files?.[0];
    if (!file) return;
    const read = await chosenFile(file);
    if ("error" in read) setError(read.error);
    else setFileB64(read.b64);
  };
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const typed = password;
    setPassword("");
    if (!fileB64 || !typed || sites.length === 0) return;
    setBusy(true);
    setError(null);
    try {
      const added = await addVaultCertificate({
        file_b64: fileB64, password: typed, label: label.trim() || DEFAULT_CERT_LABEL, sites,
      });
      toast?.show(CERT_ADDED_TOAST, { tone: "ok" });
      onAdded?.(added);
      onDone();
    } catch (err) {
      setError(describeError(err));
      setBusy(false);
    }
  };
  const cancel = () => {
    setPassword("");
    onDone();
  };
  return (
    <form className="vault-form" onSubmit={(event) => void submit(event)}>
      <Field label={CERT_FILE_LABEL}>
        <Input type="file" accept={CERT_ACCEPT} className="vault-cert__file" disabled={busy}
          onChange={(event) => void pick(event)} />
      </Field>
      <Field label={CERT_PASSWORD_LABEL}>
        <Input type="password" autoComplete="off" spellCheck={false} maxLength={VAULT_CERT_PASSWORD_MAX}
          value={password} disabled={busy} onChange={(event) => setPassword(event.target.value)} />
      </Field>
      <Field label={CERT_LABEL_LABEL}>
        <Input type="text" autoComplete="off" maxLength={VAULT_CERT_LABEL_MAX} value={label} disabled={busy}
          onChange={(event) => setLabel(event.target.value)} />
      </Field>
      <Field label={CERT_SITES_LABEL} hint={CERT_SITES_HINT}>
        <Input type="text" inputMode="url" autoComplete="off" spellCheck={false} value={sitesText} disabled={busy}
          onChange={(event) => setSitesText(event.target.value)} />
      </Field>
      {error ? <ErrorNotice message={error} /> : null}
      <div className="vault-form__actions">
        <Button variant="ghost" onClick={cancel}>Cancel</Button>
        <Button type="submit" variant="primary" loading={busy}
          disabled={!fileB64 || !password || sites.length === 0}>Add</Button>
      </div>
    </form>
  );
}
