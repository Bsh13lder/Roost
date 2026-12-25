// web/src/api/routineReview.ts — a routine's skipped changes and its allowances (smart reviewer,
// docs/plans/2026-11-24-roost-smart-reviewer.md). Shapes match roost/routine_review/models.py and
// roost/gateway/routes/routine_review.py.
import { apiRequest } from "./client";
import type { ApprovalRowOut } from "./types";

export type SkipState = "open" | "done" | "failed" | "dismissed";
export type SkipSource = "routine" | "handoff" | "room";

// A change the reviewer did not run in a routine's, a handoff's or a room's run: it waits for Do it · Dismiss, and
// Always for this routine when `may_allow` (a routine's own skip). Its title and rows are the bot's words from a run
// that read outside content, so `tainted` is always true.
export interface SkipOut {
  id: string;
  bot_id: string;
  routine_id: string | null; // null: a handoff or room chain started by your own words
  source: SkipSource;
  run_id: string;
  thread_id: string; // the run's thread (a routine's run-log thread)
  chat_thread_id: string | null; // where a chain skip's line is posted; null otherwise
  state: SkipState;
  title: string;
  rows: ApprovalRowOut[];
  created_at: string;
  may_allow: boolean;
  can_do: boolean; // false: Do it and Always can't run it (a Send with text no card showed): only Dismiss
  tainted: boolean;
}

// An "Always for this routine" the owner gave, in Roost's own fixed words ("Allowed by you: delete a task").
export interface AllowanceOut {
  id: string;
  routine_id: string;
  words: string;
  created_at: string;
}

const SKIPS = "/api/routine-skips";
const skipPath = (id: string, action: "do" | "allow" | "dismiss") => `${SKIPS}/${encodeURIComponent(id)}/${action}`;
const allowancesPath = (routineId: string) => `/api/routines/${encodeURIComponent(routineId)}/allowances`;

export const listOpenSkips = () =>
  apiRequest<{ skips: SkipOut[] }>("GET", `${SKIPS}?state=open`).then((r) => r.skips);

// The skips a Report lists, in any state; an id that is gone is left out by the server.
export const skipsByIds = (ids: readonly string[]): Promise<SkipOut[]> =>
  ids.length === 0
    ? Promise.resolve([])
    : apiRequest<{ skips: SkipOut[] }>("GET", `${SKIPS}?ids=${encodeURIComponent(ids.join(","))}`).then((r) => r.skips);

// Do it and Always answer the skip as it ended plus `text`, the run's own words (why it failed; "" when none).
export interface SkipAnswer {
  skip: SkipOut;
  text: string;
}
export const doSkip = (id: string) =>
  apiRequest<SkipAnswer>("POST", skipPath(id, "do"));
export const allowSkip = (id: string) =>
  apiRequest<SkipAnswer & { allowance: AllowanceOut }>("POST", skipPath(id, "allow"))
    .then(({ skip, text }) => ({ skip, text }));
export const dismissSkip = (id: string) =>
  apiRequest<{ skip: SkipOut }>("POST", skipPath(id, "dismiss")).then((r) => r.skip);

export const listAllowances = (routineId: string) =>
  apiRequest<{ allowances: AllowanceOut[] }>("GET", allowancesPath(routineId)).then((r) => r.allowances);
export const removeAllowance = (routineId: string, allowanceId: string) =>
  apiRequest<void>("DELETE", `${allowancesPath(routineId)}/${encodeURIComponent(allowanceId)}`);
