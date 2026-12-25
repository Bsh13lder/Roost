// Vault: certificates (docs/plans/2026-12-03-roost-vault-certificates.md C1): the words and limits in one place.
import { zonedFormat } from "../../lib/timeZone";

export const VAULT_CERTIFICATES_TITLE = "Vault: certificates";
export const VAULT_CERTIFICATES_EMPTY = "No certificates yet.";
export const VAULT_CERTIFICATES_NOTE =
  "Your bot never sees a certificate. It asks you each time it wants to use one, and Roost removes it when that task ends.";
export const ADD_CERTIFICATE = "Add a certificate";
export const ADD_CERTIFICATE_TITLE = "Add a certificate";
export const ADD_CERTIFICATE_DESCRIPTION =
  "Roost opens the file once with this password and keeps only the certificate, sealed on your Mac. The password isn't saved. Your bot never sees either; it asks you each time it wants to use it.";
export const CERT_FILE_LABEL = "Certificate file (.p12 or .pfx)";
export const CERT_PASSWORD_LABEL = "Its password";
export const CERT_LABEL_LABEL = "Label";
export const CERT_SITES_LABEL = "Use on";
export const CERT_SITES_HINT = "Sites, separated by commas, such as gob.es, seg-social.es";
export const CERT_ADDED_TOAST = "Added to Vault: certificates";
export const CERT_FILE_TOO_BIG = "That file is too big for a certificate. Choose the .p12 or .pfx file itself.";
export const CERT_FILE_UNREADABLE = "Roost couldn't read that file. Try choosing it again.";
export const CERT_ACCEPT = ".p12,.pfx";

export const DEFAULT_CERT_LABEL = "Digital certificate";
export const DEFAULT_CERT_SITES = "gob.es";

// The server's limits (roost/constants/certificates.py VAULT_CERT_*).
export const VAULT_CERT_FILE_MAX_BYTES = 65536;
export const VAULT_CERT_SITES_MAX = 10;
export const VAULT_CERT_LABEL_MAX = 80;
export const VAULT_CERT_PASSWORD_MAX = 256;
export const CERT_SOON_DAYS = 30; // an expiry this close (or past) is shown in the warning tone
const DAY_MS = 24 * 60 * 60 * 1000;

export const deleteCertificateQuestion = (label: string): string =>
  `Delete the certificate ${label}? Roost forgets it, and you'd need the file and its password to add it again.`;

// "gob.es, Seg-Social.es gob.es" → ["gob.es", "seg-social.es"]: commas or spaces, lower case, each once, at most the max.
export function parseSites(text: string): string[] {
  const sites = text.split(/[\s,]+/).map((site) => site.trim().toLowerCase()).filter(Boolean);
  return [...new Set(sites)].slice(0, VAULT_CERT_SITES_MAX);
}

const expiryFormat = () => zonedFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });

export interface Expiry {
  text: string; // "Expires 3 Dec 2027" or "Expired 1 Nov 2026"
  soon: boolean; // expired, or within CERT_SOON_DAYS
}

// The expiry on the account's clock; an unreadable date says only that it is unknown.
export function certificateExpiry(notAfter: string, now: number = Date.now()): Expiry {
  const when = new Date(notAfter);
  if (Number.isNaN(when.getTime())) return { text: "Expiry unknown", soon: false };
  const day = expiryFormat().format(when);
  const left = when.getTime() - now;
  if (left <= 0) return { text: `Expired ${day}`, soon: true };
  return { text: `Expires ${day}`, soon: left < CERT_SOON_DAYS * DAY_MS };
}

// The chosen file as base64 (the data URL's tail), read in the browser only.
export function readFileBase64(file: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const url = typeof reader.result === "string" ? reader.result : "";
      const comma = url.indexOf(",");
      if (comma < 0) reject(new Error("unreadable file"));
      else resolve(url.slice(comma + 1));
    };
    reader.onerror = () => reject(reader.error ?? new Error("unreadable file"));
    reader.readAsDataURL(file);
  });
}
