import { useState } from "react";
import { Switch } from "../../ui/Switch";
import { describeError } from "../../api/client";
import { setPrivateMode } from "../../api/privateMode";
import type { BotOut } from "../../api/types";
import { ErrorNotice } from "../ErrorNotice";

const PRIVATE_LABEL = "Private mode";
const PRIVATE_OFF_LINE = "Off: the AI reads this bot's memories and the whole chat, and keeps notes for later.";
const PRIVATE_ON_LINE = "On: the AI reads only its last few messages. No memories go out and nothing is kept for later.";

// Private mode (privacy P4, owner 2026-11-14) at the top of "What it knows": off by default.
export function PrivateModeSwitch({ bot, onChange }: { bot: BotOut; onChange: (bot: BotOut) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const toggle = async (next: boolean) => {
    setBusy(true);
    setError(null);
    try {
      onChange(await setPrivateMode(bot.id, next));
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="info-row info-row--switch">
      <Switch checked={bot.private_mode} disabled={busy} onChange={(next) => void toggle(next)}>
        {PRIVATE_LABEL}
      </Switch>
      <p className="info-row__hint">{bot.private_mode ? PRIVATE_ON_LINE : PRIVATE_OFF_LINE}</p>
      {error ? <ErrorNotice message={error} /> : null}
    </div>
  );
}
