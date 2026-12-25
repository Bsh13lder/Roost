import { useState } from "react";
import { Button } from "../../ui/Button";
import { ErrorNotice } from "../ErrorNotice";
import { describeError } from "../../api/client";
import { deleteVaultCertificate, type VaultCertificateOut } from "../../api/vaultCertificates";
import { AddCertificateSheet } from "../vault/AddCertificateSheet";
import {
  ADD_CERTIFICATE, VAULT_CERTIFICATES_EMPTY, VAULT_CERTIFICATES_NOTE, certificateExpiry, deleteCertificateQuestion,
} from "../vault/certificateConstants";

function CertificateRow({ certificate, onDelete }: { certificate: VaultCertificateOut; onDelete: () => void }) {
  const expiry = certificateExpiry(certificate.not_after);
  return (
    <li className="settings-sheet__item">
      <span className="settings-sheet__item-main">
        <span className="settings-sheet__item-label">{certificate.label}</span>
        <span className="settings-sheet__item-detail">
          {certificate.holder}
          {" · "}
          <span className={expiry.soon ? "vault-cert__expiry vault-cert__expiry--soon" : "vault-cert__expiry"}>
            {expiry.text}
          </span>
        </span>
        <span className="vault-cert__sites" aria-label="Use on">
          {certificate.sites.map((site) => <span key={site} className="vault-cert__site">{site}</span>)}
        </span>
      </span>
      <Button size="sm" variant="danger" onClick={onDelete}>Delete</Button>
    </li>
  );
}

// Vault: certificates (docs/plans/2026-12-03-roost-vault-certificates.md C1): each certificate by its label, holder,
// expiry (warning tone within 30 days or past) and Use on sites. The file and its key are never shown. Delete asks.
export function VaultCertificatesList({ certificates }: { certificates: readonly VaultCertificateOut[] }) {
  const [shown, setShown] = useState<readonly VaultCertificateOut[]>(certificates);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const remove = async (certificate: VaultCertificateOut) => {
    setError(null);
    if (!window.confirm(deleteCertificateQuestion(certificate.label))) return;
    try {
      await deleteVaultCertificate(certificate.id);
      setShown((now) => now.filter((c) => c.id !== certificate.id));
    } catch (err) {
      setError(describeError(err));
    }
  };
  return (
    <>
      {shown.length === 0 ? <p className="settings-sheet__note">{VAULT_CERTIFICATES_EMPTY}</p> : (
        <ul className="profile-card settings-sheet__list">
          {shown.map((certificate) => (
            <CertificateRow key={certificate.id} certificate={certificate} onDelete={() => void remove(certificate)} />
          ))}
        </ul>
      )}
      {error ? <ErrorNotice message={error} /> : null}
      <Button variant="secondary" onClick={() => setAdding(true)}>{ADD_CERTIFICATE}</Button>
      <p className="settings-sheet__note">{VAULT_CERTIFICATES_NOTE}</p>
      <AddCertificateSheet open={adding} onOpenChange={setAdding}
        onAdded={(certificate) => setShown((now) => [...now.filter((c) => c.id !== certificate.id), certificate])} />
    </>
  );
}
