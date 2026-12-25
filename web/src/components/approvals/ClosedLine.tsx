import type { ApprovalCardState } from "../../api/types";
import { CheckIcon, CrossIcon } from "./icons";

const YES_STATES: ReadonlySet<ApprovalCardState> = new Set(["approved", "edited"]);

// An answered card: one small centred pill with a check (you allowed it) or a cross (you said no).
export function ClosedLine({ state, text }: { state: ApprovalCardState; text: string }) {
  return (
    <p className="approval-line">
      {state === "expired" || state === "failed" ? null : YES_STATES.has(state) ? <CheckIcon /> : <CrossIcon />}
      <span>{text}</span>
    </p>
  );
}
