import type { MessageOut } from "../api/types";

// A bot's "it didn't happen" notices ("It didn't run: …", "Nothing was uploaded: …") draw as one quiet pill. The same
// one posted again and again in a row folds into its first, with a count.
const FAILURE_LEADS: readonly string[] = ["It didn't run", "Nothing was uploaded"];
// Messages that never draw (the model's own outcome, a tapback): they don't break a run of the same failure.
const SILENT_KINDS: ReadonlySet<string> = new Set(["approval_result", "reaction"]);

export function isFailureNotice(message: Pick<MessageOut, "kind" | "body">): boolean {
  return (message.kind ?? "text") === "notice" && FAILURE_LEADS.some((lead) => message.body.startsWith(lead));
}

export interface FoldedFailures {
  counts: ReadonlyMap<string, number>; // the first notice's id → how many in the run (only when more than one)
  hidden: ReadonlySet<string>; // the repeats, which draw nothing
}

export function foldFailures(messages: readonly MessageOut[]): FoldedFailures {
  const counts = new Map<string, number>();
  const hidden = new Set<string>();
  let first: MessageOut | null = null;
  for (const message of messages) {
    if (SILENT_KINDS.has(message.kind ?? "text")) continue;
    if (first !== null && isFailureNotice(message) && message.body === first.body) {
      hidden.add(message.id);
      counts.set(first.id, (counts.get(first.id) ?? 1) + 1);
    } else {
      first = isFailureNotice(message) ? message : null;
    }
  }
  return { counts, hidden };
}
