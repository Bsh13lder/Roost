// web/src/lib/mailActivity.ts: a Gmail activity line's body as a sentence (the same words as
// roost/google/mail_activity.py mail_activity_line): "Archived 12 emails · Work". Never a subject or a sender.

export interface MailActivityData {
  action: string; // archive · label · mark_read · mark_unread · trash · undo
  count: number;
  account: string;
  undid: string | null; // an undo's own line: what it undid
  undo: Record<string, unknown> | null; // the change's exact inverse; null once undone
}

const FALLBACK = "Changed some emails";
const DONE: Readonly<Record<string, string>> = {
  archive: "Archived {n}", label: "Labelled {n}", mark_read: "Marked {n} read", mark_unread: "Marked {n} unread",
  trash: "Moved {n} to the trash",
};

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
// Control characters and runs of spaces become one space, so a name can never look like two lines.
const clean = (text: string) => text.replace(/[\u0000-\u001f\u007f\s]+/g, " ").trim();

export function parseMailActivity(body: string): MailActivityData | null {
  try {
    const data: unknown = JSON.parse(body);
    if (!isRecord(data) || typeof data.action !== "string" || typeof data.count !== "number") return null;
    if (typeof data.account !== "string") return null;
    return {
      action: data.action, count: data.count, account: clean(data.account),
      undid: typeof data.undid === "string" ? data.undid : null, undo: isRecord(data.undo) ? data.undo : null,
    };
  } catch {
    return null;
  }
}

const emails = (count: number) => (count === 1 ? "1 email" : `${count} emails`);
const doneWords = (action: string, count: number) => DONE[action]?.replace("{n}", emails(count)) ?? FALLBACK;

export function mailActivityLine(body: string): string {
  const data = parseMailActivity(body);
  if (!data) return FALLBACK;
  if (data.action === "undo") return `Undid: ${doneWords(data.undid ?? "", data.count)} · ${data.account}`;
  return `${doneWords(data.action, data.count)} · ${data.account}`;
}
