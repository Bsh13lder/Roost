import { useState } from "react";
import { ErrorNotice } from "../ErrorNotice";
import { Fold } from "../../ui/Fold";
import { Segmented } from "../../ui/Segmented";
import { Switch } from "../../ui/Switch";
import { setApproval } from "../../api/bots";
import { describeError } from "../../api/client";
import type { ApprovalMode, ApprovalTopic, BotOut } from "../../api/types";
import { approvalFor, chatModeOf, type ChatMode } from "../../lib/chatMode";
import { useSpendLimit } from "../../hooks/useSpendLimit";
import {
  ALSO_ASK_TITLE, ALWAYS_ASKS_LINE, ALWAYS_ASKS_TITLE, CHANGING_TITLE, CHAT_MODE_OPTIONS, MODE_OPTIONS,
  PERMISSIONS_TITLE, TOPIC_OPTIONS, WEBSITES_TITLE, buyingLine, topicsOnSummary,
} from "../approvals/constants";

// One question of the card: its name, the three answers, and the chosen answer's line under them.
function QuestionRow<T extends string>({ title, options, value, busy, onChange }: {
  title: string; options: ReadonlyArray<{ id: T; label: string; description: string }>; value: T; busy: boolean;
  onChange: (id: T) => void;
}) {
  const described = options.find((option) => option.id === value);
  return (
    <div className="info-row">
      <span className="info-row__label">{title}</span>
      <fieldset className="approval-card__group" disabled={busy}>
        <Segmented label={title} options={options} value={value} onChange={(id) => { if (id !== value) onChange(id); }} />
      </fieldset>
      {described ? <p className="info-row__hint">{described.description}</p> : null}
    </div>
  );
}

// "Also ask first about": the same topic switches, folded away under the three questions.
function TopicsFold({ topics, busy, onToggle }: {
  topics: readonly ApprovalTopic[]; busy: boolean; onToggle: (topic: ApprovalTopic, on: boolean) => void;
}) {
  const on = TOPIC_OPTIONS.filter((topic) => topics.includes(topic.id)).length;
  return (
    <Fold id="approval-topics" title={ALSO_ASK_TITLE} summary={topicsOnSummary(on)}>
      <ul className="approval-card__topics">
        {TOPIC_OPTIONS.map((topic) => (
          <li key={topic.id}>
            <Switch checked={topics.includes(topic.id)} disabled={busy} onChange={(next) => onToggle(topic.id, next)}>
              {topic.label}
            </Switch>
          </li>
        ))}
      </ul>
    </Fold>
  );
}

// The Settings card Permissions (docs/plans/2026-11-15-roost-permissions-plain.md): three plain questions (changing
// your things, on websites, what always asks) and the topic fold. Only the words changed: every press saves the same
// wire values as before. A failed save is said here and the old answer stays (the card shows what the server sent).
export function ApprovalModeCard({ bot, onChange }: { bot: BotOut; onChange: (bot: BotOut) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const spendLimit = useSpendLimit();
  const { mode, ask_topics: topics } = bot.approval;
  // `autoReview` only from the On websites row; the other controls leave the stored value alone.
  const save = async (nextMode: ApprovalMode, nextTopics: readonly ApprovalTopic[], autoReview?: boolean) => {
    setBusy(true);
    setError(null);
    try {
      onChange(await (autoReview === undefined
        ? setApproval(bot.id, nextMode, nextTopics)
        : setApproval(bot.id, nextMode, nextTopics, autoReview)));
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  };
  const toggle = (topic: ApprovalTopic, on: boolean) =>
    save(mode, on ? [...topics, topic] : topics.filter((t) => t !== topic));
  const chooseWebsites = (next: ChatMode) => {
    const chosen = approvalFor(bot, next);
    void save(chosen.mode, chosen.askTopics, chosen.autoReview);
  };
  return (
    <section className="info-card approval-card" aria-label={PERMISSIONS_TITLE}>
      <QuestionRow title={CHANGING_TITLE} options={MODE_OPTIONS} value={mode} busy={busy}
        onChange={(id) => void save(id, topics)} />
      {bot.computer === "linux" ? (
        <QuestionRow title={WEBSITES_TITLE} options={CHAT_MODE_OPTIONS} value={chatModeOf(bot)} busy={busy}
          onChange={chooseWebsites} />
      ) : null}
      <div className="info-row">
        <span className="info-row__label">{ALWAYS_ASKS_TITLE}</span>
        <p className="info-row__hint">{ALWAYS_ASKS_LINE}</p>
        {spendLimit === null ? null : <p className="info-row__hint">{buyingLine(bot, spendLimit)}</p>}
      </div>
      <TopicsFold topics={topics} busy={busy} onToggle={(topic, on) => void toggle(topic, on)} />
      {error ? <div className="info-row"><ErrorNotice message={error} /></div> : null}
    </section>
  );
}
