// web/src/api/vaultCertificates.ts: Vault: certificates (docs/plans/2026-12-03-roost-vault-certificates.md C1,
// Contract). The file and its password only ever go out in a request body; no reply holds either.
import { apiRequest } from "./client";

export interface VaultCertificateOut {
  id: string;
  label: string;
  holder: string; // the subject's common name
  issuer: string;
  sites: string[]; // Use on
  not_after: string; // UTC ISO
  created_at: string;
  last_used_at: string | null;
}

export interface VaultCertificateIn {
  file_b64: string;
  password: string;
  label: string;
  sites: string[];
}

export interface VaultCertificatePatch {
  label?: string;
  sites?: string[];
}

const BASE = "/api/vault/certificates";
const certificatePath = (id: string) => `${BASE}/${encodeURIComponent(id)}`;

export const listVaultCertificates = () => apiRequest<VaultCertificateOut[]>("GET", BASE);
export const addVaultCertificate = (body: VaultCertificateIn) => apiRequest<VaultCertificateOut>("POST", BASE, body);
export const patchVaultCertificate = (id: string, body: VaultCertificatePatch) =>
  apiRequest<VaultCertificateOut>("PATCH", certificatePath(id), body);
export const deleteVaultCertificate = (id: string) => apiRequest<void>("DELETE", certificatePath(id));
