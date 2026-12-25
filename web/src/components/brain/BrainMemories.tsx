import { useCallback, useEffect, useRef, useState } from "react";
import * as brainApi from "../../api/brain";
import type { BrainMemoryOut } from "../../api/brain";
import { describeError } from "../../api/client";
import { useLiveState } from "../../hooks/useLiveStore";
import { Button } from "../../ui/Button";
import { Input } from "../../ui/Input";
import { ErrorNotice } from "../ErrorNotice";
import { MemoryRow } from "../memory/MemoryRow";
import { BotChip } from "./BotChip";

export const MEMORY_PAGE = 50;
const SEARCH_WAIT_MS = 250;

type Loaded = { rows: readonly BrainMemoryOut[]; total: number };

function useBrainMemories(botId: string | undefined, words: string, faded: boolean) {
  const version = useLiveState().boardVersion.memories;
  const [data, setData] = useState<Loaded | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [shown, setShown] = useState(MEMORY_PAGE);
  const latest = useRef(0); // a slower, older load never wins
  const load = useCallback(() => {
    const ticket = ++latest.current;
    brainApi.listBrainMemories({ botId, q: words, faded, limit: shown })
      .then((page) => { if (ticket === latest.current) { setData({ rows: page.memories, total: page.total }); setError(null); } })
      .catch((err: unknown) => { if (ticket === latest.current) setError(describeError(err)); });
  }, [botId, words, faded, shown]);
  useEffect(() => load(), [load, version]);
  useEffect(() => setShown(MEMORY_PAGE), [botId, words, faded]);
  return { data, error, setError, load, more: () => setShown((n) => n + MEMORY_PAGE) };
}

// The Bot brain's Memories: About you once and every bot's own, each naming its bot, with a word search.
export function BrainMemories({ botId }: { botId?: string }) {
  const [typed, setTyped] = useState("");
  const [words, setWords] = useState("");
  const [faded, setFaded] = useState(false);
  useEffect(() => {
    const timer = window.setTimeout(() => setWords(typed.trim()), SEARCH_WAIT_MS);
    return () => window.clearTimeout(timer);
  }, [typed]);
  const { data, error, setError, load, more } = useBrainMemories(botId, words, faded);
  const empty = words ? "No memories match those words." : "No memories yet. Bots remember what you tell them in the chat.";
  return (
    <section className="brain-list" aria-label="Memories">
      <div className="brain-list__tools">
        <Input controlSize="md" type="search" aria-label="Search memories" placeholder="Search memories"
          value={typed} onChange={(event) => setTyped(event.target.value)} />
        <Button variant="ghost" size="sm" aria-pressed={faded} onClick={() => setFaded((on) => !on)}>Show faded</Button>
      </div>
      {error ? <ErrorNotice message={error} onRetry={load} /> : null}
      {data === null && !error ? <p className="brain-list__empty">Loading&hellip;</p> : null}
      {data?.rows.length === 0 ? <p className="brain-list__empty">{empty}</p> : null}
      <ul className="memory-list">
        {(data?.rows ?? []).map((memory) => (
          <MemoryRow key={memory.id} memory={memory} onChanged={load} onError={setError}
            chip={<BotChip name={memory.bot_name} />} />
        ))}
      </ul>
      {data && data.rows.length < data.total ? (
        <Button variant="secondary" size="sm" onClick={more}>{`Show more (${data.total - data.rows.length} left)`}</Button>
      ) : null}
    </section>
  );
}
