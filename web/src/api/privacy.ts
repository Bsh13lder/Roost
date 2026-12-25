// web/src/api/privacy.ts: Private names (roost/gateway/routes/privacy.py,
// docs/plans/2026-12-04-roost-private-names-design.md). Names are only ever sent in a request body.
import { apiRequest } from "./client";

export type NameKind = "person" | "business";
export type NameModelState = "missing" | "downloading" | "ready" | "failed";

export interface PrivateNameOut {
  id: string;
  kind: NameKind;
  name: string;
  variants: string[];
  note: string;
}

export interface PrivateNameIn {
  kind: NameKind;
  name: string;
  variants: string[];
  note?: string;
}

// A name the finder saw in your chats; nothing is hidden until you choose Hide.
export interface NameSuggestion {
  id: string;
  name: string;
  seen: number;
}

export interface PrivacySettings {
  find_names: boolean;
  model: NameModelState;
}

// One row of What was hidden: `kind` is person, business or address.
export interface HiddenRow {
  placeholder: string;
  kind: string;
  value: string;
  listed: boolean;
}

const NAMES = "/api/privacy/names";
const namePath = (id: string) => `${NAMES}/${encodeURIComponent(id)}`;

export const listPrivateNames = () => apiRequest<PrivateNameOut[]>("GET", NAMES);
export const addPrivateName = (body: PrivateNameIn) => apiRequest<PrivateNameOut>("POST", NAMES, body);
export const editPrivateName = (id: string, body: Partial<PrivateNameIn>) =>
  apiRequest<PrivateNameOut>("PATCH", namePath(id), body);
export const deletePrivateName = (id: string) => apiRequest<void>("DELETE", namePath(id));
export const getPrivacySettings = () => apiRequest<PrivacySettings>("GET", "/api/privacy/settings");
export const setFindNames = (find_names: boolean) =>
  apiRequest<PrivacySettings>("PUT", "/api/privacy/settings", { find_names });
export const listHidden = (threadId: string) =>
  apiRequest<HiddenRow[]>("GET", `/api/threads/${encodeURIComponent(threadId)}/hidden`);

const SUGGESTIONS = "/api/privacy/suggestions";
const suggestionPath = (id: string, action: "hide" | "dismiss") => `${SUGGESTIONS}/${encodeURIComponent(id)}/${action}`;
export const listSuggestions = () => apiRequest<NameSuggestion[]>("GET", SUGGESTIONS);
export const hideSuggestion = (id: string, note: string) =>
  apiRequest<PrivateNameOut>("POST", suggestionPath(id, "hide"), note ? { note } : {});
export const dismissSuggestion = (id: string) => apiRequest<void>("POST", suggestionPath(id, "dismiss"));
