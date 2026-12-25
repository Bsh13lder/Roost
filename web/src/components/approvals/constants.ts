// The words and limits of the approval modes and cards, in one place. Permissions in plain words
// (docs/plans/2026-11-15-roost-permissions-plain.md): only the names changed; the wire values ("ask", "auto_edit",
// "plan", the topics, `auto_review`) never change. roost/approvals/texts.py (MODE_LABELS, PLAN_CARD_NAME) says the
// same names; keep the two together.
import type { ApprovalMode, ApprovalTopic } from "../../api/types";

// The Settings card, top to bottom: three plain questions, then the topic fold.
export const PERMISSIONS_TITLE = "Permissions";
export const CHANGING_TITLE = "Changing your things";
export const MODE_OPTIONS: ReadonlyArray<{ id: ApprovalMode; label: string; description: string }> = [
  { id: "ask", label: "Ask me first", description: "Every change waits for your OK on a card." },
  { id: "auto_edit", label: "Just do it", description: "Ordinary changes happen at once, each with Undo. Risky ones still ask." },
  { id: "plan", label: "Show me a plan", description: "It lists its changes on one card first. Accept runs them all." },
];
// The fixed line (the hard floor, in words): no switch, always shown.
export const ALWAYS_ASKS_TITLE = "Always asks";
export const ALWAYS_ASKS_LINE =
  "Paying by card, password and email changes, and anything in routines or from other bots always wait for your OK, whatever you pick above.";

export const PROPOSAL_CARD_NAME = "Proposal";
// The fold under the three questions: the same topics, closed until opened.
export const ALSO_ASK_TITLE = "Also ask first about";
export const topicsOnSummary = (count: number) => (count === 0 ? "None" : `${count} on`);

export const TOPIC_OPTIONS: ReadonlyArray<{ id: ApprovalTopic; label: string }> = [
  { id: "files", label: "Files" },
  { id: "tasks", label: "Tasks" },
  { id: "money", label: "Money" },
  { id: "notes", label: "Notes" },
  { id: "documents", label: "Documents" },
  { id: "projects", label: "Projects" },
  { id: "memory", label: "Memory" },
  { id: "team", label: "Team" },
  { id: "routines", label: "Routines" },
  // Programs: run_program and write_file in the bot's own workspace. Off, they just run in a clean run.
  { id: "programs", label: "Programs" },
  // Email: sorting your Gmail (label, archive, mark read, trash). Sending always shows its card.
  { id: "mail", label: "Email" },
];

// C3: the bot's ordinary clicks and typing on its own computer, shown as the chat mode (owner decision 2026-10-25):
// the composer's pill and the Permissions card's On websites row offer the same three. Click freely is the default.
// Ask me first is the "browsing" topic, Click and check is `auto_review` (lib/chatMode.ts). Paying and sending always ask.
export const WEBSITES_TITLE = "On websites";
export type ChatMode = "ask" | "browse" | "auto";
export const CHAT_MODE_TITLE = "Chat mode"; // the pill's name for a screen reader only
export const CHAT_MODE_OPTIONS: ReadonlyArray<{ id: ChatMode; label: string; description: string }> = [
  { id: "ask", label: "Ask me first", description: "Every click on its computer waits for your OK." },
  { id: "browse", label: "Click freely", description: "Ordinary clicks just happen. Buttons it can't read still ask." },
  { id: "auto", label: "Click and check", description: "It also asks its own model about buttons it can't read, instead of you." },
];
// The screen acts whose card shows a picture of the button (CU_ACT_TOOLS in roost/constants.py), and upload_picture,
// whose card shows the picture it would upload (owner, 2026-12-05).
export const UPLOAD_PICTURE_TOOL = "upload_picture";
export const CU_ACT_TOOLS: ReadonlySet<string> = new Set(["click", "type", "press_key", UPLOAD_PICTURE_TOOL]);
export const UPLOAD_PICTURE_ALT = "The picture it would upload";
export const CROP_FAILED = "Couldn't load the picture of the button.";

export const FOLDERS_TITLE = "Folders it may use";
export const ACCESS_OPTIONS = [
  { id: "read", label: "Read only" },
  { id: "read_write", label: "Read and write" },
] as const;
export const READ_POLICY_OPTIONS = [
  { id: "ask_each", label: "Ask every time" },
  { id: "ask_session", label: "Ask once per session" },
] as const;
export const SCOPE_OPTIONS = [
  { id: "bot", label: "This bot" },
  { id: "all", label: "All bots" },
] as const;
export const FOLDER_HINT = "Keys, system folders and dot-folders inside it stay hidden.";
// Files to bots (Task 4): a cloud drive's folder (~/Library/CloudStorage/<drive>) may be shared now. iCloud Drive
// lives in ~/Library/Mobile Documents, which stays off limits, so it is not named.
export const CLOUD_FOLDER_HINT =
  "Proton Drive and Dropbox are under Locations in the window that opens. "
  + "If your Mac asks whether Roost may use files in it, choose Allow.";

// Content from outside has one name wherever a person reads it (roost/approvals/texts.py OUTSIDE_CONTENT_MARK):
// the red line on a step, the chip on a card or a record, and the chat's quiet mark.
export const FROM_WEB_PAGE = "From a web page";
export const OUTSIDE_CONTENT_MARK = FROM_WEB_PAGE;
export const FROM_WEB_CONTENT = FROM_WEB_PAGE;
export const HARD_FLOOR_BADGE = ALWAYS_ASKS_TITLE; // a step at the hard floor

// Ask card (Task 14; plain words 2026-11-15). The answers on the wire stay yes · yes_session · no.
export const YES = "Allow";
export const OPEN_SITE = "Open";   // an Open card: a site the bot wants to open (roost/talk/new_site.py)
export const DONT_OPEN = "Don't open";
export const YES_SESSION = "Allow for this session";
export const NO = "Don't allow";
export const ACCEPT = "Accept";
export const EDIT = "Edit";
export const DECLINE = "Decline";
export const SEND = "Send";
// The Send card (owner, 2026-11-03; roost/approvals/send_card.py): the bot's own text waits for one of these.
export const SEND_CARD_NAME = "Ready to send";
export const SEND_IT = "Send";
export const DONT_SEND = "Don't send";
export const CHANGE_IT = "Change it…";
export const CHANGE_IT_LABEL = "What should it say instead?";
export const SEND_CHANGE = "Send change";
export const CHANGE_MAX_CHARS = 4000; // the server's limit on an edit (APPROVAL_EDIT_TEXT_MAX)
export const SENT_LEAD = "You said send:";
export const NOT_SENT_LEAD = "Not sent:";
export const CHANGED_LEAD = "You asked for a change:";
// A row the Send card shows whole, in a box that scrolls when it is long (rows.py DRAFT_ROW_KEY).
export const DRAFT_ROW_KEY = "draft";

// A diff shows this many lines before "Open full diff" (the server cuts at the same number).
export const DIFF_SHOWN_LINES = 400;
export const OPEN_FULL_DIFF = "Open full diff";
export const OPEN_FULL_ROWS = "Open full";
export const UNDO = "Undo";

// A closed card, as the quiet line that replaces its buttons (roost/approvals/texts.py says the same lines to the bot).
export const EXPIRED_LINE = "Replaced by a newer question.";
export const ACCEPTED_PROPOSAL_LINE = "You accepted the proposal.";
export const DECLINED_PROPOSAL_LINE = "You declined the proposal.";
export const EDITED_PROPOSAL_LINE = "You asked for changes to the proposal.";
export const FAILED_LINE = "It didn't run.";
export const EDIT_LABEL = "What should change?";
export const FULL_DIFF_FAILED = "Couldn't open the full diff. Try again.";
// Options cards (roost/choices/texts.py says the same to the bot).
export const TYPE_YOUR_OWN = "Type your own";
export const DISMISS = "Dismiss";
export const SAFE_MARK = "Safe choice";
export const CHOICE_SEND = "Send";
export const CHOICE_OWN_MAX = 1000;
export const CHOICE_ANSWERED_LINE = "You answered.";
export const CHOICE_DISMISSED_LINE = "Dismissed: counts as No.";

export const ALREADY_ANSWERED = "Already answered.";
// An answered options card, shrunk to one line (lead task 07): "✓ You answered: Tuesday", the options behind a toggle.
export const CHOICE_DONE_LEAD = "You answered:";
export const CHOICE_SHOW_OPTIONS = "Show options";
export const CHOICE_YOUR_ANSWER = " (your answer)";

// The Pay card (owner, 2026-11-05, roost/payments/): the card parts the page asks for, then Pay · Don't pay.
export const PAY_CARD_NAME = "Ready to pay";
export const PAY_IT = "Pay";
export const DONT_PAY = "Don't pay";
export const PAID_LEAD = "You paid:";
export const NOT_PAID_LEAD = "Not paid:";
export const PAY_NEW_CARD = "Another card";
export const PAY_SAVE_CARD = "Save this card in Vault: cards (never the security code)";
export const PAY_LOADING = "Reading the payment page…";
export const PAY_FIELDS_FAILED = "Couldn't read the payment page. You can still pay or take control.";
export const PAY_NO_FIELDS = "The page asks for no card details here. Pay clicks the button.";
export const PAY_NOTE = "Roost types your card into the page; the bot never sees it.";
export const CARD_PART_LABELS = {
  number: "Card number", exp: "Expiry (MM/YY)", name: "Name on card", cvc: "Security code (CVC)",
} as const;
export const CARD_PART_AUTOCOMPLETE = {
  number: "cc-number", exp: "cc-exp", name: "cc-name", cvc: "cc-csc",
} as const;
export const CARD_PART_MAX = { number: 23, exp: 7, name: 80, cvc: 4 } as const;
export const savedCardLabel = (brand: string, last4: string) =>
  `${brand.charAt(0).toUpperCase()}${brand.slice(1)} ending ${last4}`;

// The Purchase card (buy on your word, owner 2026-12-10, roost/purchases/): Allow · Don't allow, and Up to.
export const PURCHASE_CARD_NAME = "Purchase card";
export const PURCHASE_SITE_LABEL = "Site";
export const PURCHASE_AMOUNT_LABEL = "Amount";
export const AMOUNT_NOT_SHOWN = "Amount not shown";
export const UP_TO_LABEL = "Up to";
export const UP_TO_HINT = "The most it may spend on this site for the rest of this task.";
export const UP_TO_NOT_A_NUMBER = "Type a number for Up to, like 30.";
export const UP_TO_MAX_CHARS = 12;
// The Permissions card's buying line and Settings → Spend limit. The limit is a plain number shown in euros.
export const SPEND_LIMIT_TITLE = "Spend limit";
export const SPEND_LIMIT_SIGN = "€";
export const SPEND_LIMIT_MAX = 100000; // the server's bounds (roost/purchases/constants.py)
export const SPEND_LIMIT_NOTE = "The most one purchase may cost when you ask a bot to buy. 0 means it always asks first.";
export const SPEND_LIMIT_NOT_A_NUMBER = `Type a number from 0 to ${SPEND_LIMIT_MAX}.`;
export const SPEND_LIMIT_SAVE = "Save";
export const ALWAYS_ASKS_BEFORE_BUYING = "Always asks before buying.";
const BUYING_MODE = "auto_edit"; // Just do it: Ask me first and Show me a plan keep every card
const BUYING_ASK_TOPIC = "browsing"; // On websites on Ask me first keeps every card too
const BUYING_COMPUTER = "linux"; // only a bot on its Linux computer clicks on pages
// Whether a purchase you ask for can run with no card for this bot (roost/purchases/gate.py; the phone's
// buysOnYourWord is the same rule).
export const buysOnYourWord = (
  bot: { approval: { mode: string; ask_topics: readonly string[] }; computer?: string }, limit: number,
) => bot.approval.mode === BUYING_MODE && !bot.approval.ask_topics.includes(BUYING_ASK_TOPIC)
  && bot.computer === BUYING_COMPUTER && limit > 0;
export const buyingLine = (bot: Parameters<typeof buysOnYourWord>[0], limit: number) =>
  (buysOnYourWord(bot, limit)
    ? `In your chat, a purchase you ask for runs if it costs up to ${SPEND_LIMIT_SIGN}${limit}; above that it asks once.`
    : ALWAYS_ASKS_BEFORE_BUYING);
