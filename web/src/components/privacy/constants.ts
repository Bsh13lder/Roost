// Private names (docs/plans/2026-12-04-roost-private-names-design.md): the words in one place.
export const PRIVATE_NAMES_TITLE = "Private names";
export const PRIVACY_GROUP_TITLE = "Privacy";
export const PRIVATE_NAMES_EMPTY = "No private names yet.";
export const PRIVATE_NAMES_NOTE =
  "Roost hides these from the AI on every call and puts the real name back in what you read. Capital letters and accents do not matter.";
export const ADD_NAME = "Add a name";
export const EDIT_NAME = "Edit a name";
export const HIDE_A_NAME = "Hide a name…";
export const WHAT_WAS_HIDDEN = "What was hidden";
export const HIDDEN_EMPTY = "Nothing was hidden in this chat.";
export const HIDDEN_NOTE = "Roost shows these here only. Placeholders are what the AI saw instead of the real value.";
export const ALWAYS_HIDE = "Always hide";
export const FIND_NAMES_LABEL = "Also find names I didn't list (uses about 300 MB, may miss some)";
export const MODEL_STATE_WORDS = {
  missing: "",
  downloading: "Downloading…",
  ready: "Ready",
  failed: "The download failed. Switch it off and on to try again.",
} as const;
export const FIND_NAMES_NOTE =
  "Roost looks for people's names in what you write and suggests them here. Nothing is hidden until you tap Hide.";
export const SUGGESTIONS_TITLE = "Found in your chats";
export const HIDE_ACTION = "Hide";
export const DONT_HIDE_ACTION = "Don't hide";
export const NOTE_LABEL = "Who is this?";
export const NOTE_PLACEHOLDER = "Who is this? (optional)";
export const NOTE_HINT = "Optional. A few words the AI sees, like \"my lawyer\".";
export const NOTE_MAX = 40; // roost.privacy.constants.NAME_NOTE_MAX_CHARS
export const seenTimes = (seen: number): string => `seen ${seen} times`;
export const NAME_LABEL = "Name";
export const KIND_LABEL = "Kind";
export const VARIANTS_LABEL = "Other spellings";
export const VARIANTS_HINT = "Nicknames or other spellings, separated by commas.";
export const KIND_OPTIONS = [
  { value: "person", label: "Person" },
  { value: "business", label: "Business" },
] as const;
export const NAME_MAX = 80; // roost.privacy.constants.NAME_MAX_CHARS
export const NAME_VARIANTS_MAX = 10;
export const MODEL_POLL_MS = 3000;

export const deleteNameQuestion = (name: string): string => `Stop hiding ${name}? It will go to the AI as written.`;

export const parseVariants = (text: string): string[] =>
  text.split(",").map((part) => part.trim()).filter((part) => part.length > 0);
