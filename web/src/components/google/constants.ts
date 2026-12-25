// Every on-screen word of Google accounts and the Google pages the setup guide opens, in one place. The cozy words
// rule: never "OAuth", "scope", "token", "IMAP", "client secret" or "API" on screen; Google's two values are "your
// Google app's two codes". roost/gateway/routes/google.py says BAD_ID the same way; keep the two together.

export const GOOGLE_TITLE = "Google accounts";
export const GOOGLE_NOT_CONNECTED = "Not connected";
export const googleCount = (n: number) => (n === 0 ? GOOGLE_NOT_CONNECTED : `${n} ${n === 1 ? "account" : "accounts"}`);

// The first code's shape (roost/constants/google.py GOOGLE_CLIENT_ID_RE).
export const GOOGLE_CLIENT_ID_RE = /^[0-9]{6,}-[a-z0-9]{10,}\.apps\.googleusercontent\.com$/;
export const BAD_FIRST_CODE = "That doesn't look like a Google app's first code. It ends in .apps.googleusercontent.com.";

export const COPY = "Copy";
export const COPIED = "Copied";
export const DONE = "Done";
export const OPEN = "Open";

export interface StepHint {
  readonly label: string; // what the box or button on Google's page is called
  readonly value?: string; // what to put there or pick
  readonly copy?: boolean; // a value to paste: it gets its own Copy button
}

export interface GoogleStep {
  readonly id: string;
  readonly title: string;
  readonly url: string;
  readonly lines: readonly string[];
  readonly fills: readonly StepHint[]; // Google's boxes and what goes in each
  readonly clicks: readonly string[]; // Google's buttons, in order, drawn as buttons
}

const CONSOLE = "https://console.cloud.google.com";
export const APP_NAME = "Roost";
export const YOUR_EMAIL = "your email";

export const GOOGLE_STEPS: readonly GoogleStep[] = [
  {
    id: "project", title: "Make your Google app", url: `${CONSOLE}/projectcreate`,
    lines: ["Sign in with the Google account you want Roost to use, if Google asks."],
    fills: [{ label: "Project name", value: APP_NAME, copy: true }], clicks: ["Create"],
  },
  {
    id: "gmail", title: "Turn on Gmail", url: `${CONSOLE}/apis/library/gmail.googleapis.com`,
    lines: ["Check that your new Roost project is picked at the top of the page."],
    fills: [], clicks: ["Enable"],
  },
  {
    id: "drive", title: "Turn on Google Drive", url: `${CONSOLE}/apis/library/drive.googleapis.com`,
    lines: ["The same as Gmail, for Google Drive."],
    fills: [], clicks: ["Enable"],
  },
  {
    id: "branding", title: "Name it and add yourself", url: `${CONSOLE}/auth/branding`,
    lines: ["Press Get started, then fill in the four short pages. Put your own email in both email boxes."],
    fills: [
      { label: "App name", value: APP_NAME, copy: true }, { label: "User support email", value: YOUR_EMAIL },
      { label: "Audience", value: "External" }, { label: "Contact email", value: YOUR_EMAIL },
    ],
    clicks: ["Get started", "Create"],
  },
  {
    id: "codes", title: "Make the two codes", url: `${CONSOLE}/auth/clients/create`,
    lines: [
      "Google then shows your Google app's two codes. Copy each one and paste it below.",
      "The first ends in .apps.googleusercontent.com. Roost keeps the second sealed and never shows it again.",
    ],
    fills: [{ label: "Application type", value: "Desktop app" }, { label: "Name", value: APP_NAME, copy: true }],
    clicks: ["Create"],
  },
  {
    id: "audience", title: "Add your Gmail addresses", url: `${CONSOLE}/auth/audience`,
    lines: [
      "Under Test users press Add users, add every Gmail address you'll connect, then Save.",
      "Google asks each account to sign in again once a week. Roost tells you, and it's one tap on your Mac.",
      "When you sign in, Google says it hasn't verified this app. That's expected: it's your own app. Choose Advanced, then Go to Roost.",
    ],
    fills: [], clicks: ["Add users", "Save"],
  },
];

export const FILL_WORD = "Fill in";
export const CLICK_WORD = "Then press";
export const GUIDE_LEAD = "Six short steps on Google's own pages, once. Each Open button opens the right page in a new tab.";
export const FIRST_CODE = "First code";
export const SECOND_CODE = "Second code";
export const FIRST_CODE_HINT = "Ends in .apps.googleusercontent.com";
export const SAVE_CODES = "Save the two codes";
export const CODES_SAVED = "Saved. Do the last step, then sign in below.";
export const CHANGE_APP = "Change your Google app";
export const HIDE_GUIDE = "Hide the steps";

// Adding an account.
export const ADD_TITLE = "Add an account";
export const ADD_ACCOUNT = "Add account";
export const LET_GMAIL = "Let Roost read and sort your Gmail";
export const LET_DRIVE = "Let Roost save files to a Roost folder in your Google Drive";
export const NAME_LABEL = "Name";
export const NAME_HINT = "Like Work or Personal. Left empty, Roost names it after you sign in.";
export const SIGN_IN = "Sign in with Google";
export const SAVE_CODES_FIRST = "Save your Google app's two codes first (step 5).";
export const PICK_ONE = "Turn on Gmail or Google Drive, or both.";
export const ADD_ON_MAC = "Add Google accounts on your Mac.";
export const MAIN_BOT_NOTE = "A new account is on for your main bot. Choose Which bots to add others.";
export const NO_ACCOUNTS = "No Google accounts yet.";
export const LOADING = "Loading your Google accounts…";

// An account's row.
export const CONNECTED = "Connected";
export const SIGN_IN_AGAIN = "Sign in again";
export const signInAgainIn = (days: number) =>
  days <= 0 ? "Sign in again today" : `Sign in again in ${days} ${days === 1 ? "day" : "days"}`;
export const GMAIL_CHIP = "Gmail";
export const DRIVE_CHIP = "Drive";
export const RENAME = "Rename";
export const SAVE = "Save";
export const CANCEL = "Cancel";
export const WHICH_BOTS = "Which bots";
export const DISCONNECT = "Disconnect";
export const YES_DISCONNECT = "Yes, disconnect";
export const KEEP_IT = "Keep it";
export const disconnectQuestion = (name: string) =>
  `Disconnect ${name}? Roost signs out of it at Google and forgets it. Your mail and files stay in Google.`;

// Coming back from Google's page (/?google=connected or /?google=failed&why=…).
export const RETURN_CONNECTED = "Connected. Your main bot can use it now.";
const RETURN_FAILED: Readonly<Record<string, string>> = {
  expired: "That sign-in link was already used or is too old. Try Add account again.",
  denied: "Google's page was cancelled, so nothing was added. Try Add account again and allow Roost.",
  failed: "The sign-in didn't finish. Try Add account again.",
};
export const returnLine = (google: string, why: string | null | undefined): string | null => {
  if (google === "connected") return RETURN_CONNECTED;
  if (google !== "failed") return null;
  return RETURN_FAILED[why ?? ""] ?? RETURN_FAILED.failed;
};
export const DONE_STORAGE_KEY = "roost.google.guide.done";
