import { useEffect, useState } from "react";
import { Switch } from "../../ui/Switch";
import { ErrorNotice } from "../ErrorNotice";
import { Group } from "./SettingsGroups";
import { describeError } from "../../api/client";
import { getPrivacySettings, setFindNames, type PrivacySettings } from "../../api/privacy";
import {
  FIND_NAMES_LABEL, FIND_NAMES_NOTE, MODEL_POLL_MS, MODEL_STATE_WORDS, PRIVACY_GROUP_TITLE, PRIVATE_NAMES_TITLE,
} from "../privacy/constants";

export function useNameModel(open: boolean): [PrivacySettings | null, (on: boolean) => Promise<void>, string | null] {
  const [settings, setSettings] = useState<PrivacySettings | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    let live = true;
    getPrivacySettings().then((s) => { if (live) setSettings(s); })
      .catch((err: unknown) => { if (live) setError(describeError(err)); });
    return () => { live = false; };
  }, [open]);
  // While the name model downloads, ask again every few seconds until it settles.
  const downloading = settings?.find_names === true && settings.model === "downloading";
  useEffect(() => {
    if (!open || !downloading) return;
    const timer = window.setInterval(() => {
      getPrivacySettings().then(setSettings).catch((err: unknown) => setError(describeError(err)));
    }, MODEL_POLL_MS);
    return () => window.clearInterval(timer);
  }, [open, downloading]);
  const change = async (on: boolean) => {
    setError(null);
    try {
      setSettings(await setFindNames(on));
    } catch (err) {
      setError(describeError(err));
    }
  };
  return [settings, change, error];
}

export function PrivacyGroup({ names, open, onOpenNames }: {
  names: number | "error" | null; open: boolean; onOpenNames: () => void;
}) {
  const [settings, change, error] = useNameModel(open);
  const state = settings?.find_names ? MODEL_STATE_WORDS[settings.model] : "";
  const count = names === null ? null : names === "error" ? "Couldn't load" : `${names} ${names === 1 ? "name" : "names"}`;
  return (
    <Group title={PRIVACY_GROUP_TITLE}>
      <button type="button" className="profile-row" onClick={onOpenNames}>
        <span className="profile-row__label">{PRIVATE_NAMES_TITLE}</span>
        {count ? <span className="profile-row__value">{count}</span> : null}
      </button>
      <div className="settings-sheet__field">
        <Switch checked={settings?.find_names ?? false} disabled={settings === null}
          onChange={(on) => void change(on)}>{FIND_NAMES_LABEL}</Switch>
        <p className="settings-sheet__note">{FIND_NAMES_NOTE}</p>
        {state ? <p className="settings-sheet__note" role="status">{state}</p> : null}
        {error ? <ErrorNotice message={error} /> : null}
      </div>
    </Group>
  );
}
