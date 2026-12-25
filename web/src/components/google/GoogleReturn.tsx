import { Suspense, lazy, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import type { GoogleOutcome } from "./GoogleAccountsSheet";

// The sheet is its own chunk, loaded only when it opens.
const GoogleAccountsSheet = lazy(() => import("./GoogleAccountsSheet").then((m) => ({ default: m.GoogleAccountsSheet })));

// The address's marks (roost/gateway/routes/google.py _back); kept here, not in constants.ts, so the main bundle
// doesn't carry the sheet's words.
const RETURN_PARAM = "google";
const RETURN_WHY_PARAM = "why";
const OUTCOMES = new Set(["connected", "failed"]);

// Back from Google's sign-in page (/?google=connected or /?google=failed&why=…): the outcome is kept here and the
// marks come off the address at once (replace), so a reload or Back never says it again; the sheet says how it went.
function outcomeOf(params: URLSearchParams): GoogleOutcome | null {
  const google = params.get(RETURN_PARAM);
  return google !== null && OUTCOMES.has(google) ? { google, why: params.get(RETURN_WHY_PARAM) } : null;
}

export function GoogleReturn() {
  const [params, setParams] = useSearchParams();
  const [outcome, setOutcome] = useState<GoogleOutcome | null>(null);
  const marked = outcomeOf(params);
  useEffect(() => {
    if (marked === null) return;
    setOutcome(marked);
    const next = new URLSearchParams(params);
    next.delete(RETURN_PARAM);
    next.delete(RETURN_WHY_PARAM);
    setParams(next, { replace: true });
    // Only a new mark counts: params change again once the marks come off.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [marked?.google, marked?.why]);
  const shown = outcome ?? marked;
  if (shown === null) return null;
  return (
    <Suspense fallback={null}>
      <GoogleAccountsSheet open onClose={() => setOutcome(null)} outcome={shown} />
    </Suspense>
  );
}

// Settings' row opens the same sheet with no outcome.
export function LazyGoogleAccountsSheet({ onClose }: { onClose: () => void }) {
  return (
    <Suspense fallback={null}>
      <GoogleAccountsSheet open onClose={onClose} />
    </Suspense>
  );
}
