// web/src/api/purchases.ts: the account's spend limit (buy on your word, owner 2026-12-10).
import { apiRequest } from "./client";

export interface SpendLimitOut {
  limit: number; // the most one purchase may cost on your word; 0 means every purchase asks
}

const LIMIT_PATH = "/api/purchases/limit";

// Fired on window after a save, so a line that shows the limit (Permissions) reads it again with no reload.
export const SPEND_LIMIT_CHANGED = "roost:spend-limit";

export const getSpendLimit = () => apiRequest<SpendLimitOut>("GET", LIMIT_PATH);
// 200 with the limit saved; 422 (a plain sentence) for a number outside 0–100000.
export async function putSpendLimit(limit: number): Promise<SpendLimitOut> {
  const saved = await apiRequest<SpendLimitOut>("PUT", LIMIT_PATH, { limit });
  window.dispatchEvent(new CustomEvent<SpendLimitOut>(SPEND_LIMIT_CHANGED, { detail: saved }));
  return saved;
}
