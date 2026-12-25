import { Button } from "../../ui/Button";
import { BotChip } from "../brain/BotChip";

export interface DecisionItem {
  id: string; // the memory's id
  question: string;
  answer: string;
  when: string;
  botName?: string; // given: the row names its bot (the Bot brain)
}

// The decisions' rows (the Info tab's card and the Bot brain): the question, your answer, when, and Forget so the
// bot may ask again.
export function DecisionList({ items, onForget }: { items: readonly DecisionItem[]; onForget: (id: string) => void }) {
  return (
    <ul className="decisions__list">
      {items.map((d) => (
        <li key={d.id} className="decisions__item">
          <div className="decisions__text">
            {d.botName ? <BotChip name={d.botName} /> : null}
            <p className="decisions__question">{d.question}</p>
            <p className="decisions__answer">{d.answer}</p>
            <p className="decisions__when">{d.when}</p>
          </div>
          <Button size="sm" variant="secondary" onClick={() => onForget(d.id)}>Forget</Button>
        </li>
      ))}
    </ul>
  );
}
