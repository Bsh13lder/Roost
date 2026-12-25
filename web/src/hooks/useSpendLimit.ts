import { useEffect, useState } from "react";
import { SPEND_LIMIT_CHANGED, getSpendLimit, type SpendLimitOut } from "../api/purchases";

// The account's spend limit for a line that only shows it: null while it loads and when it can't be read, so the
// line is left out instead of saying a number Roost doesn't know. A failed read is not reported here: the line is
// optional, and Settings → Spend limit, where the number is set, says its own load failure. A save in Settings
// (SPEND_LIMIT_CHANGED) is shown at once.
export function useSpendLimit(): number | null {
  const [limit, setLimit] = useState<number | null>(null);
  useEffect(() => {
    let live = true;
    getSpendLimit()
      .then((got) => { if (live) setLimit(got.limit); })
      .catch(() => { if (live) setLimit(null); });
    const saved = (event: Event) => setLimit((event as CustomEvent<SpendLimitOut>).detail.limit);
    window.addEventListener(SPEND_LIMIT_CHANGED, saved);
    return () => { live = false; window.removeEventListener(SPEND_LIMIT_CHANGED, saved); };
  }, []);
  return limit;
}
