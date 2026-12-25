import type { BotOut } from "../../api/types";
import { Select, type SelectOption } from "../../ui/Select";

export const ALL_BOTS = "all";
export const ALL_BOTS_LABEL = "All bots";

// The main bot first, then the others by name.
export function botsInOrder(bots: readonly BotOut[]): BotOut[] {
  return [...bots].sort((a, b) => Number(b.is_primary) - Number(a.is_primary) || a.name.localeCompare(b.name));
}

// The Bot brain's bot filter: All bots, or one bot (main bot first).
export function BotFilter({ bots, value, onChange }: {
  bots: readonly BotOut[];
  value: string;
  onChange: (value: string) => void;
}) {
  const options: SelectOption[] = [
    { value: ALL_BOTS, label: ALL_BOTS_LABEL },
    ...botsInOrder(bots).map((bot) => ({ value: bot.id, label: bot.name })),
  ];
  return <Select label="Show bot" size="md" value={value} onChange={onChange} options={options} />;
}
