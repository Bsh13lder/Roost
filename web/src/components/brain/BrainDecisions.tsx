import { useCallback, useEffect, useRef, useState } from "react";
import * as brainApi from "../../api/brain";
import type { BrainDecisionOut } from "../../api/brain";
import { describeError } from "../../api/client";
import * as memoriesApi from "../../api/memories";
import { useLiveState } from "../../hooks/useLiveStore";
import { decidedAt } from "../../lib/decisions";
import { ErrorNotice } from "../ErrorNotice";
import { DecisionList } from "../profile/DecisionList";

// The Bot brain's Decisions: the options you picked on every bot's options cards, each naming its bot, with
// Forget so that bot may ask again.
export function BrainDecisions({ botId }: { botId?: string }) {
  const version = useLiveState().boardVersion.memories;
  const [rows, setRows] = useState<readonly BrainDecisionOut[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const latest = useRef(0); // a slower, older load never wins
  const load = useCallback(() => {
    const ticket = ++latest.current;
    brainApi.listBrainDecisions(botId)
      .then((loaded) => { if (ticket === latest.current) { setRows(loaded); setError(null); } })
      .catch((err: unknown) => { if (ticket === latest.current) setError(describeError(err)); });
  }, [botId]);
  useEffect(() => load(), [load, version]);
  const forget = async (id: string) => {
    try {
      await memoriesApi.forgetMemory(id);
      setRows((now) => (now ?? []).filter((row) => row.id !== id));
    } catch (err) {
      setError(describeError(err));
    }
  };
  const items = (rows ?? []).map((d) => ({
    id: d.id, question: d.question, answer: d.answer, when: decidedAt(d.decided_at), botName: d.bot_name,
  }));
  return (
    <section className="brain-list decisions" aria-label="Decisions">
      {error ? <ErrorNotice message={error} onRetry={load} /> : null}
      {rows === null && !error ? <p className="brain-list__empty">Loading&hellip;</p> : null}
      {rows?.length === 0 ? (
        <p className="brain-list__empty">No decisions yet. When you pick an answer on an options card, it shows here.</p>
      ) : null}
      {items.length > 0 ? <DecisionList items={items} onForget={(id) => void forget(id)} /> : null}
    </section>
  );
}
