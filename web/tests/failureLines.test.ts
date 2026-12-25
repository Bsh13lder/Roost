import { describe, expect, it } from "vitest";
import type { ApprovalStepOut } from "../src/api/types";
import { picturePlace } from "../src/components/approvals/CropView";
import { closedLine } from "../src/lib/approvals";
import { foldFailures, isFailureNotice } from "../src/lib/failureLines";
import type { MessageOut } from "../src/api/types";

const msg = (id: string, body: string, kind: string = "notice"): MessageOut =>
  ({ id, body, kind, role: "system", seq: 1, thread_id: "t", created_at: "2026-12-06T10:00:00Z" }) as unknown as MessageOut;

describe("failure lines", () => {
  it("knows a failure notice", () => {
    expect(isFailureNotice(msg("a", "Nothing was uploaded: the page changed."))).toBe(true);
    expect(isFailureNotice(msg("a", "It didn't run: x"))).toBe(true);
    expect(isFailureNotice(msg("a", "It didn't run: x", "text"))).toBe(false);
    expect(isFailureNotice(msg("a", "Stopped."))).toBe(false);
  });

  it("folds identical neighbours into the first with a count", () => {
    const same = "Nothing was uploaded: the page changed first.";
    const { counts, hidden } = foldFailures([msg("1", same), msg("2", same), msg("r", "x", "approval_result"), msg("3", same)]);
    expect(counts.get("1")).toBe(3);
    expect([...hidden]).toEqual(["2", "3"]);
  });

  it("keeps different failures, and a break starts a new run", () => {
    const { counts, hidden } = foldFailures([
      msg("1", "It didn't run: a"), msg("2", "It didn't run: b"), msg("3", "Hello", "text"), msg("4", "It didn't run: b"),
    ]);
    expect(counts.size).toBe(0);
    expect(hidden.size).toBe(0);
  });
});

describe("the upload card's words", () => {
  const step = {
    tool: "upload_picture", topic: "browsing", title: "Upload your photos to upwork.com?", detail: "", floor: "commit_click",
    tainted_basis: false, session_offer: false, crop: null, diff: null,
    rows: [{ key: "picture_row", label: "Picture", value: "Picture 2 of 4 you sent in this chat", truncated: false }],
  } as unknown as ApprovalStepOut;

  it("shows which picture as '2 of 4'", () => {
    expect(picturePlace(step)).toBe("2 of 4");
    expect(picturePlace({ ...step, rows: [] })).toBe("");
  });

  it("an answered question loses its question mark", () => {
    const card = { kind: "ask", state: "approved", steps: [step] } as unknown as Parameters<typeof closedLine>[0];
    expect(closedLine(card)).toBe("You said yes: Upload your photos to upwork.com");
  });
});
