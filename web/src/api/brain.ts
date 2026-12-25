// web/src/api/brain.ts — the Bot brain hub: every bot's memories and decisions in one list, each naming its bot.
// Shapes match roost/gateway/routes/brain.py.
import { apiRequest } from "./client";
import type { MemoryKind, MemoryOut } from "./types";

// A memory with its bot's name; null is About you, shared by every bot.
export interface BrainMemoryOut extends MemoryOut {
  bot_name: string | null;
}

export interface BrainMemoryPage {
  memories: BrainMemoryOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface BrainDecisionOut {
  id: string; // the memory's id: Forget is DELETE /api/memories/{id}
  bot_id: string;
  bot_name: string;
  question: string;
  answer: string;
  decided_at: string;
  tainted: boolean;
}

export interface BrainMemoryQuery {
  botId?: string;
  kind?: MemoryKind;
  q?: string;
  faded?: boolean;
  limit?: number;
  offset?: number;
}

function queryString(fields: Record<string, string | number | boolean | undefined>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(fields)) {
    if (value !== undefined && value !== "" && value !== false) params.set(key, String(value));
  }
  const text = params.toString();
  return text ? `?${text}` : "";
}

export function listBrainMemories(query: BrainMemoryQuery = {}): Promise<BrainMemoryPage> {
  const qs = queryString({
    bot_id: query.botId, kind: query.kind, q: query.q?.trim(), faded: query.faded, limit: query.limit, offset: query.offset,
  });
  return apiRequest<BrainMemoryPage>("GET", `/api/brain/memories${qs}`);
}

export function listBrainDecisions(botId?: string): Promise<BrainDecisionOut[]> {
  return apiRequest<{ decisions: BrainDecisionOut[] }>("GET", `/api/brain/decisions${queryString({ bot_id: botId })}`)
    .then((body) => body.decisions);
}
