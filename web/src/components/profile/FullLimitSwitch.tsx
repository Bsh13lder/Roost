import { useEffect, useState } from "react";
import { Switch } from "../../ui/Switch";
import { describeError } from "../../api/client";
import * as usageApi from "../../api/usage";
import type { BotOut } from "../../api/types";
import { ErrorNotice } from "../ErrorNotice";
import { FULL_LIMIT_LABEL } from "../routines/constants";
import { zoneStamp } from "../routines/zoneTime";

const stillOn = (until: string | null) => until !== null && Date.parse(until) > Date.now();

// "Use the full limit until it resets" on the Settings page. Only this switch can turn it on, and only while Roost can
// read the usage limit (the 10% reserve needs it): with no reading (GET /api/usage `readable`) it is hidden, unless it
// is still on, so it can be turned off.
export function FullLimitSwitch({ bot, onChange }: { bot: BotOut; onChange: (bot: BotOut) => void }) {
  const [readable, setReadable] = useState<boolean | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    usageApi.getUsage().then((usage) => { if (live) setReadable(usage.readable); }).catch(() => { if (live) setReadable(false); });
    return () => { live = false; };
  }, []);
  const on = stillOn(bot.full_limit_until);
  if (readable !== true && !on) return null;
  const toggle = async (next: boolean) => {
    setError(null);
    try {
      onChange(await usageApi.setFullLimit(bot.id, next));
    } catch (err) {
      setError(describeError(err));
    }
  };
  return (
    <div className="info-row info-row--switch full-limit">
      <Switch checked={on} onChange={(next) => void toggle(next)}>{FULL_LIMIT_LABEL}</Switch>
      {on ? <p className="info-row__hint">On until {zoneStamp(bot.full_limit_until)}</p> : null}
      {error ? <ErrorNotice message={error} /> : null}
    </div>
  );
}
