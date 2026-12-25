// The bot a row belongs to, as a small chip of its name; About you (no bot) reads "About you".
export const ABOUT_YOU_CHIP = "About you";

export function BotChip({ name }: { name: string | null }) {
  return <span className={name === null ? "bot-chip bot-chip--shared" : "bot-chip"}>{name ?? ABOUT_YOU_CHIP}</span>;
}
