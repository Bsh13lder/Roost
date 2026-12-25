// What was hidden (Private names): this chat's placeholders with their real values, from
// GET /api/threads/{id}/hidden. The map is shown here and nowhere else. A name Roost found on its own gets
// Always hide, which lists it in Settings → Privacy → Private names.
import { useEffect, useState } from "react";
import { Button } from "../../ui/Button";
import { Sheet } from "../../ui/Sheet";
import { ErrorNotice } from "../ErrorNotice";
import { describeError } from "../../api/client";
import { addPrivateName, listHidden, type HiddenRow } from "../../api/privacy";
import { ALWAYS_HIDE, HIDDEN_EMPTY, HIDDEN_NOTE, WHAT_WAS_HIDDEN } from "../privacy/constants";

export function HiddenSheet({ threadId, open, onOpenChange }: {
  threadId: string; open: boolean; onOpenChange: (open: boolean) => void;
}) {
  const [rows, setRows] = useState<readonly HiddenRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    let live = true;
    setRows(null);
    setError(null);
    listHidden(threadId).then((loaded) => { if (live) setRows(loaded); })
      .catch((err: unknown) => { if (live) setError(describeError(err)); });
    return () => { live = false; };
  }, [open, threadId]);
  const alwaysHide = async (row: HiddenRow) => {
    setError(null);
    try {
      await addPrivateName({ kind: row.kind === "business" ? "business" : "person", name: row.value, variants: [] });
      setRows((now) => (now ?? []).map((r) => (r.placeholder === row.placeholder ? { ...r, listed: true } : r)));
    } catch (err) {
      setError(describeError(err));
    }
  };
  return (
    <Sheet open={open} onOpenChange={onOpenChange} title={WHAT_WAS_HIDDEN} description={HIDDEN_NOTE}>
      {rows !== null && rows.length === 0 ? <p className="settings-sheet__note">{HIDDEN_EMPTY}</p> : null}
      {rows !== null && rows.length > 0 ? (
        <ul className="profile-card settings-sheet__list">
          {rows.map((row) => (
            <li key={row.placeholder} className="settings-sheet__item">
              <span className="settings-sheet__item-main">
                <span className="settings-sheet__item-label">{`${row.placeholder} → ${row.value}`}</span>
              </span>
              {row.listed || row.kind === "address" ? null
                : <Button size="sm" variant="secondary" onClick={() => void alwaysHide(row)}>{ALWAYS_HIDE}</Button>}
            </li>
          ))}
        </ul>
      ) : null}
      {error ? <ErrorNotice message={error} /> : null}
    </Sheet>
  );
}
