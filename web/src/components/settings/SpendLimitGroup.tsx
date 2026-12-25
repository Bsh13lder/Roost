import { useEffect, useState } from "react";
import { describeError } from "../../api/client";
import { getSpendLimit, putSpendLimit } from "../../api/purchases";
import { Button } from "../../ui/Button";
import { Input } from "../../ui/Input";
import { readUpTo } from "../approvals/PurchaseFields";
import {
  SPEND_LIMIT_NOT_A_NUMBER, SPEND_LIMIT_NOTE, SPEND_LIMIT_SAVE, SPEND_LIMIT_SIGN, SPEND_LIMIT_TITLE,
  UP_TO_MAX_CHARS,
} from "../approvals/constants";
import { Group } from "./SettingsGroups";

// Settings → Spend limit (buy on your word, owner 2026-12-10): the most one purchase may cost when you ask a bot to
// buy; 0 means it always asks. Loaded as the sheet opens; Save shows only once the number differs from the saved one.
export function SpendLimitGroup({ open }: { open: boolean }) {
  const [saved, setSaved] = useState<number | null>(null);
  const [typed, setTyped] = useState("");
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return undefined;
    let live = true;
    getSpendLimit()
      .then((got) => { if (live) { setSaved(got.limit); setTyped(String(got.limit)); } })
      .catch((err: unknown) => {
        console.warn("Roost could not load the spend limit.", err);
        if (live) setProblem(describeError(err));
      });
    return () => { live = false; };
  }, [open]);

  const save = async () => {
    const limit = readUpTo(typed);
    if (limit === null || Number.isNaN(limit)) {   // the bounds are the server's to say
      setProblem(SPEND_LIMIT_NOT_A_NUMBER);
      return;
    }
    setSaving(true);
    setProblem(null);
    try {
      const got = await putSpendLimit(limit);
      setSaved(got.limit);
      setTyped(String(got.limit));
    } catch (err: unknown) {
      console.warn("Roost could not save the spend limit.", err);
      setProblem(describeError(err));
    } finally {
      setSaving(false);
    }
  };

  const changed = saved !== null && typed.trim() !== String(saved);
  return (
    <Group title={SPEND_LIMIT_TITLE}>
      <form className="settings-sheet__field" onSubmit={(event) => { event.preventDefault(); void save(); }}>
        <label className="settings-sheet__label" htmlFor="spend-limit">{SPEND_LIMIT_TITLE}</label>
        <span className="purchase__money">
          <span className="purchase__currency" aria-hidden="true">{SPEND_LIMIT_SIGN}</span>
          <Input id="spend-limit" controlSize="sm" value={typed} disabled={saved === null || saving} inputMode="decimal"
            maxLength={UP_TO_MAX_CHARS} autoComplete="off" spellCheck={false}
            onChange={(event) => setTyped(event.target.value)} />
          {changed ? <Button type="submit" variant="primary" size="sm" loading={saving}>{SPEND_LIMIT_SAVE}</Button> : null}
        </span>
        {problem ? <p className="settings-sheet__note" role="alert">{problem}</p> : null}
        <p className="settings-sheet__note">{SPEND_LIMIT_NOTE}</p>
      </form>
    </Group>
  );
}
