import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Badge } from "../../ui/Badge";
import { Button } from "../../ui/Button";
import { Input } from "../../ui/Input";
import { describeError } from "../../api/client";
import * as questionsApi from "../../api/questions";
import type { QuestionOut } from "../../api/questions";
import { useLiveState } from "../../hooks/useLiveStore";
import { BotChip } from "../brain/BotChip";
import { ErrorNotice } from "../ErrorNotice";
import { FROM_WEB_PAGE } from "../approvals/constants";

interface RowProps {
  question: QuestionOut;
  onGone: (id: string) => void;
  showBot: boolean;
}

function QuestionRow({ question, onGone, showBot }: RowProps) {
  const [answer, setAnswer] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async (work: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try { await work(); onGone(question.id); } catch (err) { setError(describeError(err)); } finally { setBusy(false); }
  };
  return (
    <li className="question-row">
      {showBot && question.bot_name ? <BotChip name={question.bot_name} /> : null}
      <p className="question-row__text">{question.question}</p>
      <p className="question-row__default">Carrying on with: {question.default_choice}</p>
      {question.why ? <p className="question-row__why">{question.why}</p> : null}
      {question.tainted ? <Badge tone="danger">{FROM_WEB_PAGE}</Badge> : null}
      <div className="question-row__answer">
        <Input controlSize="md" aria-label={`Your answer to: ${question.question}`} value={answer}
          onChange={(event) => setAnswer(event.target.value)} />
        <Button size="sm" variant="primary" disabled={busy || !answer.trim()}
          onClick={() => void run(() => questionsApi.answerQuestion(question.id, answer.trim()))}>Answer</Button>
        <Button size="sm" variant="ghost" disabled={busy} onClick={() => void run(() => questionsApi.dismissQuestion(question.id))}>Dismiss</Button>
      </div>
      {error ? <p className="question-row__error" role="alert">{error}</p> : null}
    </li>
  );
}

// "Questions" on the Info tab (under Routines): what the bot wondered while it worked alone, and the default it
// carried on with. Answer posts your answer as your own message; Dismiss closes it quietly.
export interface QuestionBookProps {
  botId?: string; // left out: every bot's questions, each naming its bot (the Bot brain)
  emptyText?: string; // given: an empty book says so instead of hiding
}

export function QuestionBook({ botId, emptyText }: QuestionBookProps) {
  const headId = useId();
  const version = useLiveState().routineVersion?.questions;
  const [questions, setQuestions] = useState<readonly QuestionOut[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const latest = useRef(0);
  const load = useCallback(() => {
    const ticket = ++latest.current;
    questionsApi.listQuestions(botId)
      .then((loaded) => { if (ticket === latest.current) { setQuestions(loaded); setError(null); } })
      .catch((err: unknown) => { if (ticket === latest.current) setError(describeError(err)); });
  }, [botId]);
  useEffect(() => load(), [load, version]);
  if (questions?.length === 0 && !error && !emptyText) return null;
  return (
    <section className="info-card question-book" aria-labelledby={headId}>
      <h3 className="routines__title" id={headId}>Questions</h3>
      {questions?.length === 0 && emptyText ? <p className="question-book__empty">{emptyText}</p> : null}
      <ul className="question-book__list">
        {(questions ?? []).map((q) => (
          <QuestionRow key={q.id} question={q} showBot={!botId} onGone={(id) => setQuestions((now) => (now ?? []).filter((one) => one.id !== id))} />
        ))}
      </ul>
      {error ? <ErrorNotice message={error} onRetry={load} /> : null}
    </section>
  );
}
