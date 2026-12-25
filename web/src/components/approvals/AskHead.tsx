import type { ReactNode } from "react";
import type { ApprovalStepOut } from "../../api/types";
import { UPLOAD_PICTURE_TOOL } from "./constants";
import { QuestionIcon, SendIcon, UploadIcon } from "./icons";

// The site an upload card names: its Site row, else the end of "Upload your photos to {host}?".
export function uploadHost(step: ApprovalStepOut): string {
  const row = step.rows.find((r) => r.key === "site");
  if (row?.value) return row.value;
  const named = /\bto ([^\s?]+)\??$/.exec(step.title);
  return named ? named[1] : "";
}

function tileIcon(step: ApprovalStepOut, send: boolean): ReactNode {
  if (step.tool === UPLOAD_PICTURE_TOOL) return <UploadIcon />;
  return send ? <SendIcon /> : <QuestionIcon />;
}

// The top of an Ask or Send card: a tinted tile, the question in bold and one muted line in plain words under it.
export function AskHead({ step, send = false, children }: { step: ApprovalStepOut; send?: boolean; children?: ReactNode }) {
  return (
    <div className="ask-head">
      <span className="ask-head__tile" aria-hidden="true">{tileIcon(step, send)}</span>
      <div className="ask-head__text">
        <span className="ask-head__question">{step.title}</span>
        {step.detail ? <span className="ask-head__sub">{step.detail}</span> : null}
        {children}
      </div>
    </div>
  );
}
