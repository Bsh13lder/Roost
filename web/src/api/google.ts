// web/src/api/google.ts: your Google app and Google accounts (Gmail and Drive), and Undo on a mail line. Shapes match
// roost/gateway/routes/google.py and roost/google/views.py. The app's second code is write-only: no answer holds it.
import { ApiError, apiRequest } from "./client";
import type { MessageOut } from "./types";

const enc = encodeURIComponent;

export interface GoogleAppOut {
  client_id_hint: string; // the first code's project number only, "123456789012-…"
}

export type GoogleAccountState = "ok" | "expired";

export interface GoogleAccountOut {
  id: string;
  name: string;
  email: string;
  gmail: boolean;
  drive: boolean;
  bot_ids: string[];
  state: GoogleAccountState;
  sign_in_again_in_days: number | null; // a "testing" app's week nearly over; null once it lasts or ended
}

export interface GoogleOverview {
  app: GoogleAppOut | null;
  redirect_uri: string;
  accounts: GoogleAccountOut[];
}

export interface GoogleConnectIn {
  name?: string;
  gmail: boolean;
  drive: boolean;
  account_id?: string; // Sign in again: the same account
}

export const getGoogle = () => apiRequest<GoogleOverview>("GET", "/api/google");
export const putGoogleApp = (body: { client_id: string; client_secret: string }) =>
  apiRequest<{ app: GoogleAppOut }>("PUT", "/api/google/app", body);
export const connectGoogle = (body: GoogleConnectIn) => apiRequest<{ url: string }>("POST", "/api/google/connect", body);
export const patchGoogleAccount = (id: string, body: { name?: string; bot_ids?: string[] }) =>
  apiRequest<GoogleAccountOut>("PATCH", `/api/google/accounts/${enc(id)}`, body);
export const deleteGoogleAccount = (id: string) => apiRequest<void>("DELETE", `/api/google/accounts/${enc(id)}`);
// Undo of a Gmail activity line, at once: answers the "Undid: …" line, or 409 "Already undone.".
export const undoMailActivity = (messageId: string) =>
  apiRequest<{ message: MessageOut }>("POST", `/api/mail-activity/${enc(messageId)}/undo`, {});

// Where a sign-in address may lead: Google's own sign-in page, or (the scripted Google) Roost's own callback.
const SIGN_IN_HOST = "accounts.google.com";
const LOCAL_HOST = "127.0.0.1";

export function isSignInAddress(url: string): boolean {
  try {
    const parsed = new URL(url);
    return (parsed.protocol === "https:" && parsed.hostname === SIGN_IN_HOST)
      || (parsed.protocol === "http:" && parsed.hostname === LOCAL_HOST);
  } catch {
    return false;
  }
}

// Google's sign-in page, in this tab: Google sends the browser back to Roost's own address when it is done.
export function goToGoogle(url: string): void {
  if (!isSignInAddress(url)) throw new ApiError(0, "Roost got a sign-in address it doesn't trust, so it stayed here.");
  window.location.assign(url);
}
