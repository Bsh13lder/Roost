import { useState } from "react";
import { ErrorNotice } from "../ErrorNotice";
import { Badge } from "../../ui/Badge";
import { Button } from "../../ui/Button";
import type { ApprovalCardOut } from "../../api/types";
import { PayCard } from "./PayCard";
import { PurchaseFields, offersUpTo, readUpTo } from "./PurchaseFields";
import { SendCard } from "./SendCard";
import { AskHead, uploadHost } from "./AskHead";
import { StepCrop } from "./CropView";
import { StepRow } from "./StepRow";
import {
  DONT_OPEN, FROM_WEB_CONTENT, HARD_FLOOR_BADGE, NO, OPEN_SITE, PURCHASE_CARD_NAME, UP_TO_NOT_A_NUMBER, UPLOAD_PICTURE_TOOL,
  YES, YES_SESSION,
} from "./constants";
import { ClosedLine } from "./ClosedLine";
import { closedLine } from "../../lib/approvals";
import { useAnswer } from "./useAnswer";

// An Ask card: one step and Allow · Allow for this session (only when offered) · Don't allow; an Open card says Open · Don't open. Once answered, or if it arrives
// closed, it is the answer as one quiet line.
export function ApprovalCard({ card }: { card: ApprovalCardOut }) {
  if (card.pay) return <PayCard card={card} />;
  return card.send ? <SendCard card={card} /> : <AskCard card={card} />;
}

function AskCard({ card: incoming }: { card: ApprovalCardOut }) {
  const { card, pressed, error, send } = useAnswer(incoming);
  const purchase = incoming.purchase ?? null;
  const [upTo, setUpTo] = useState(purchase?.up_to == null ? "" : String(purchase.up_to));
  const [upToError, setUpToError] = useState<string | null>(null);
  if (card.state !== "open") return <ClosedLine state={card.state} text={closedLine(card)} />;
  // A Purchase card's Allow carries Up to; an empty box leaves it to the server (the amount read).
  const allow = () => {
    const most = purchase && offersUpTo(purchase) ? readUpTo(upTo) : null;
    if (most !== null && Number.isNaN(most)) return setUpToError(UP_TO_NOT_A_NUMBER);
    setUpToError(null);
    return void send("yes", most === null ? undefined : { up_to: most });
  };
  const opensSite = card.steps.length === 1 && card.steps[0].tool === "open_page" && card.steps[0].floor === "new_site";
  const [first, ...more] = card.steps;
  const upload = first?.tool === UPLOAD_PICTURE_TOOL;
  return (
    <div className="approval approval--ask" role="group" aria-label={purchase ? PURCHASE_CARD_NAME : "Needs your OK"}>
      {upload ? <StepCrop cardId={card.id} index={0} step={first} hero host={uploadHost(first)} /> : null}
      {first ? (
        <AskHead step={first}>
          {first.floor ? <Badge tone="warn">{HARD_FLOOR_BADGE}</Badge> : null}
        </AskHead>
      ) : null}
      {(card.from_web ?? card.tainted) ? <Badge tone="danger" className="message__taint">{FROM_WEB_CONTENT}</Badge> : null}
      <ul className="approval__steps">
        {first ? <StepRow key={0} cardId={card.id} index={0} step={first} lead hero={upload} /> : null}
        {more.map((step, index) => <StepRow key={index + 1} cardId={card.id} index={index + 1} step={step} />)}
      </ul>
      {purchase ? <PurchaseFields purchase={purchase} upTo={upTo} disabled={pressed} onUpTo={setUpTo} /> : null}
      <div className="approval__actions">
        <Button variant="primary" disabled={pressed} onClick={allow}>{opensSite ? OPEN_SITE : YES}</Button>
        <Button disabled={pressed} onClick={() => void send("no")}>{opensSite ? DONT_OPEN : NO}</Button>
      </div>
      {card.session_offer ? (
        <Button variant="ghost" className="approval__session" disabled={pressed} onClick={() => void send("yes_session")}>{YES_SESSION}</Button>
      ) : null}
      {upToError ? <p className="approval__note" role="alert">{upToError}</p> : null}
      {error ? <ErrorNotice message={error} /> : null}
    </div>
  );
}
