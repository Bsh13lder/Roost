import { useCallback, useEffect, useRef, useState } from "react";
import { getGoogle, type GoogleAccountOut, type GoogleAppOut, type GoogleOverview } from "../../api/google";
import { listBots } from "../../api/bots";
import { describeError } from "../../api/client";
import { onLiveFrame } from "../../hooks/useLiveStore";
import { useMediaQuery } from "../../hooks/useMediaQuery";
import { Button } from "../../ui/Button";
import { Sheet } from "../../ui/Sheet";
import { ErrorNotice } from "../ErrorNotice";
import { PHONE_QUERY } from "../panel/panelTabs";
import { GoogleAccountRow, type PickableBot } from "./GoogleAccountRow";
import { GoogleAddAccount } from "./GoogleAddAccount";
import { GoogleSetupGuide } from "./GoogleSetupGuide";
import {
  ADD_ACCOUNT, ADD_ON_MAC, CHANGE_APP, GOOGLE_TITLE, HIDE_GUIDE, LOADING, NO_ACCOUNTS, RETURN_CONNECTED, returnLine,
} from "./constants";

export interface GoogleOutcome {
  google: string; // "connected" or "failed"
  why?: string | null; // expired · denied · failed
}

// GET /api/google, again on every google_changed frame. Only the newest load may answer.
function useOverview(open: boolean) {
  const [overview, setOverview] = useState<GoogleOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const latest = useRef(0);
  const reload = useCallback(() => {
    const ticket = ++latest.current;
    getGoogle()
      .then((loaded) => { if (ticket === latest.current) { setOverview(loaded); setError(null); } })
      .catch((err: unknown) => { if (ticket === latest.current) setError(describeError(err)); });
  }, []);
  useEffect(() => { if (open) reload(); }, [open, reload]);
  useEffect(() => onLiveFrame((frame) => {
    if (frame.type === "google_changed") reload();
  }), [reload]);
  return { overview, setOverview, error, reload };
}

// Your bots for Which bots: a failed load only leaves the list empty (the row still works).
function useBots(open: boolean): readonly PickableBot[] {
  const [bots, setBots] = useState<readonly PickableBot[]>([]);
  useEffect(() => {
    if (!open) return;
    let live = true;
    listBots().then((loaded) => { if (live) setBots(loaded); })
      .catch((err: unknown) => console.warn("Google accounts could not load your bots.", err));
    return () => { live = false; };
  }, [open]);
  return bots;
}

const withAccount = (overview: GoogleOverview, account: GoogleAccountOut): GoogleOverview =>
  ({ ...overview, accounts: overview.accounts.map((a) => (a.id === account.id ? account : a)) });
const withoutAccount = (overview: GoogleOverview, id: string): GoogleOverview =>
  ({ ...overview, accounts: overview.accounts.filter((a) => a.id !== id) });
const withApp = (overview: GoogleOverview, app: GoogleAppOut): GoogleOverview => ({ ...overview, app });

export interface GoogleAccountsSheetProps {
  open: boolean;
  onClose: () => void;
  outcome?: GoogleOutcome; // how a sign-in on Google's page ended, when the sheet opened on the way back
}

// Google accounts (Gmail and Drive): the step-by-step setup while there is no Google app, then your accounts and
// Add account. Signing in needs the Mac's own browser, so a phone only lists and changes accounts.
export function GoogleAccountsSheet({ open, onClose, outcome }: GoogleAccountsSheetProps) {
  const phone = useMediaQuery(PHONE_QUERY);
  const { overview, setOverview, error, reload } = useOverview(open);
  const bots = useBots(open);
  const [guiding, setGuiding] = useState(false);
  const [adding, setAdding] = useState(false);
  const notice = outcome ? returnLine(outcome.google, outcome.why) : null;
  const update = (change: (o: GoogleOverview) => GoogleOverview) => setOverview((now) => (now ? change(now) : now));
  const app = overview?.app ?? null;
  const accounts = overview?.accounts ?? [];
  const showGuide = !phone && overview !== null && (app === null || guiding);
  const showAdd = !phone && overview !== null && (showGuide || adding || accounts.length === 0);
  return (
    <Sheet open={open} size={phone ? "full" : "default"} title={GOOGLE_TITLE}
      onOpenChange={(next) => { if (!next) onClose(); }}>
      <div className="settings-sheet google-sheet">
        {notice ? (
          <p className={`google-sheet__notice${notice === RETURN_CONNECTED ? "" : " google-sheet__notice--failed"}`}
            role="status">{notice}</p>
        ) : null}
        {error ? <ErrorNotice message={error} onRetry={reload} /> : null}
        {overview === null && !error ? <p className="settings-sheet__note">{LOADING}</p> : null}
        {showGuide ? (
          <GoogleSetupGuide saved={app !== null} onSaved={(saved) => { update((o) => withApp(o, saved)); setGuiding(true); }} />
        ) : null}
        {overview !== null && accounts.length > 0 ? (
          <ul className="profile-card settings-sheet__list google-sheet__accounts">
            {accounts.map((account) => (
              <GoogleAccountRow key={account.id} account={account} bots={bots} phone={phone}
                onChanged={(a) => update((o) => withAccount(o, a))} onRemoved={(id) => update((o) => withoutAccount(o, id))} />
            ))}
          </ul>
        ) : null}
        {overview !== null && app !== null && accounts.length === 0 && phone ? (
          <p className="settings-sheet__note">{NO_ACCOUNTS}</p>
        ) : null}
        {phone && overview !== null ? <p className="settings-sheet__note">{ADD_ON_MAC}</p> : null}
        {showAdd ? <GoogleAddAccount ready={app !== null} /> : null}
        {!phone && overview !== null && !showAdd ? (
          <Button variant="secondary" onClick={() => setAdding(true)}>{ADD_ACCOUNT}</Button>
        ) : null}
        {!phone && app !== null ? (
          <Button variant="ghost" size="sm" onClick={() => setGuiding((now) => !now)}>{guiding ? HIDE_GUIDE : CHANGE_APP}</Button>
        ) : null}
      </div>
    </Sheet>
  );
}
