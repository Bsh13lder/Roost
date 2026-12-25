// web/src/lib/myTurn.ts — the rows My turn adds for what bots ask outside a chat: open questions in the question
// book, routine proposals that wait for Approve or Decline and skill proposals that wait for Save skill. Skipped
// changes are not rows: they are Recently blocked (`blockedRows`, smart reviewer).
import type { ProposalOut } from "../api/proposals";
import type { QuestionOut } from "../api/questions";
import type { KeyRequestOut } from "../api/connectors";
import type { SkillProposalOut } from "../api/skills";
import type { SkipOut } from "../api/routineReview";
import type { BotOut } from "../api/types";

export interface AskRow {
  key: string;
  to: string;
  text: string;
}

const PROPOSAL_WORDS = { create: "New routine", change: "Change routine", pause: "Pause routine" } as const;
const SKILL_WORDS = { create: "New skill", change: "Change skill" } as const;
const A_CHANGE = "a change"; // a skip with no title (the server's rows say the same in roost/my_turn.py)
const SOURCE_WORDS = { handoff: "Handoff", room: "Room" } as const; // roost/my_turn.py SOURCE_WORDS

export interface BlockedRow {
  skip: SkipOut;
  to: string;
  text: string;
}

// A routine's skip opens its run log; a chain skip with no routine opens the bot's chat.
const skipLink = (s: SkipOut): string =>
  s.routine_id === null
    ? `/bots/${encodeURIComponent(s.bot_id)}`
    : `/bots/${encodeURIComponent(s.bot_id)}/routines/${encodeURIComponent(s.routine_id)}/log`;

const skipWhere = (s: SkipOut, routineNames: Readonly<Record<string, string>>): string =>
  s.source === "routine" ? (s.routine_id === null ? "" : routineNames[s.routine_id] ?? "") : SOURCE_WORDS[s.source];

// Recently blocked: "<Bot> skipped: <title> · <where>" (routine name, Handoff or Room), newest first, bots on the team only.
export function blockedRows(
  skips: readonly SkipOut[], bots: Readonly<Record<string, BotOut>>, routineNames: Readonly<Record<string, string>>,
): BlockedRow[] {
  const newestFirst = [...skips].filter((s) => bots[s.bot_id])
    .sort((a, b) => (a.created_at < b.created_at ? 1 : a.created_at > b.created_at ? -1 : 0) || (a.id < b.id ? 1 : -1));
  return newestFirst.map((s) => ({
    skip: s,
    to: skipLink(s),
    text: `${bots[s.bot_id].name} skipped: ${s.title || A_CHANGE} · ${skipWhere(s, routineNames)}`.replace(/ · $/, ""),
  }));
}

// Rows for bots still on the team, proposals first (they block a decision), each opening the bot's chat or its Info tab.
// Skill proposals come after routine proposals and before questions.
export function askRows(
  questions: readonly QuestionOut[], proposals: readonly ProposalOut[], bots: Readonly<Record<string, BotOut>>,
  skillProposals: readonly SkillProposalOut[] = [], keyRequests: readonly KeyRequestOut[] = [],
): AskRow[] {
  const proposalRows = proposals.filter((p) => bots[p.bot_id]).map((p) => ({
    key: `proposal-${p.id}`, to: `/bots/${p.bot_id}`,
    text: `${bots[p.bot_id].name} · ${PROPOSAL_WORDS[p.action]} · ${p.payload?.name ?? p.routine_name ?? ""}`.replace(/ · $/, ""),
  }));
  const questionRows = questions.filter((q) => bots[q.bot_id]).map((q) => ({
    key: `question-${q.id}`, to: `/bots/${q.bot_id}?panel=settings`, text: `${bots[q.bot_id].name} · ${q.question}`,
  }));
  const skillRows = skillProposals.filter((p) => bots[p.bot_id]).map((p) => ({
    key: `skill-proposal-${p.id}`, to: `/bots/${p.bot_id}`,
    text: `${bots[p.bot_id].name} · ${SKILL_WORDS[p.action]} · ${(p.action === "create" ? p.payload.name : p.skill_name) ?? ""}`
      .replace(/ · $/, ""),
  }));
  const keyRows = keyRequests.filter((r) => bots[r.bot_id]).map((r) => ({
    key: `key-request-${r.id}`, to: `/bots/${r.bot_id}`, text: `${bots[r.bot_id].name} · Add a key · ${r.service}`,
  }));
  return [...proposalRows, ...skillRows, ...keyRows, ...questionRows];
}
