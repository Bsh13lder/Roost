import { useCallback, useEffect, useRef, useState } from "react";
import * as reviewApi from "../api/routineReview";
import type { SkipOut } from "../api/routineReview";
import { listAllRoutines } from "../api/routines";
import { describeError } from "../api/client";
import { useLiveState } from "./useLiveStore";

// One word per live routine_skip frame (its id and state), so a skip that opens or is answered anywhere reloads.
const skipsSignature = (skips: Readonly<Record<string, SkipOut>> | undefined) =>
  Object.values(skips ?? {}).map((skip) => `${skip.id}:${skip.state}`).sort().join(",");

async function loadSkips(): Promise<{ skips: SkipOut[]; names: Record<string, string> }> {
  const skips = await reviewApi.listOpenSkips();
  if (skips.length === 0) return { skips, names: {} };
  const routines = await listAllRoutines();
  return { skips, names: Object.fromEntries(routines.map((routine) => [routine.id, routine.name])) };
}

// The open skipped routine changes for My turn (smart reviewer), with their routines' names, reloaded on a
// routine_skip frame or routines_changed. Only the newest load may answer.
export function useOpenSkips() {
  const live = useLiveState();
  const signature = skipsSignature(live.routineSkips);
  const version = live.routineVersion?.routines ?? 0;
  const [skips, setSkips] = useState<readonly SkipOut[]>([]);
  const [names, setNames] = useState<Readonly<Record<string, string>>>({});
  const [error, setError] = useState<string | null>(null);
  const latest = useRef(0);
  const reload = useCallback(() => {
    const ticket = ++latest.current;
    loadSkips()
      .then((found) => { if (ticket === latest.current) { setSkips(found.skips); setNames(found.names); setError(null); } })
      .catch((err: unknown) => { if (ticket === latest.current) setError(describeError(err)); });
  }, []);
  useEffect(() => reload(), [reload, signature, version]);
  return { skips, names, error, reload };
}
