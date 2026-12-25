import type { CSSProperties } from "react";
import type { RobotBadge } from "./moments";
import type { Point } from "./screenbot";

// The status badge on a Screenbot's screen (docs/plans/2026-11-14-roost-screenbots.md): a spark on the top edge
// while On it, and a dot on the corner for Asking you ("?"), Stuck ("!"), the sign-in wait ("?" in the calm
// colour) and Off duty. The mark on the dot shows only when glyphs do (above 32 px); below that the dot is
// solid, so even the sidebar's small avatars say which state a bot is in. Colours are classes in robot.css.
const one = (value: number) => Number(value.toFixed(2));
const DOT_R = 4.2;
const SPARK = "M0 -3.4L.9 -.9L3.4 0L.9 .9L0 3.4L-.9 .9L-3.4 0L-.9 -.9Z";
const QUESTION = "M-1.35 -1.3C-1.35 -2.9 1.45 -2.9 1.45 -1.2C1.45 -.1 0 -.1 0 .9";

function Mark({ kind }: { kind: RobotBadge }) {
  if (kind === "off") return null;
  const stem = kind === "stuck" ? "M0 -2.6V.7" : QUESTION;
  return (
    <g className="robot__badge-mark">
      <path className="robot__badge-line" d={stem} strokeWidth="1.25" />
      <circle className="robot__badge-ink" cy="2.25" r=".72" />
    </g>
  );
}

export interface BadgeProps {
  kind: RobotBadge;
  at: Point; // the corner it sits on
  run: number; // how far along the top edge the spark travels, to the left
  marks: boolean; // the "?" or "!" on the dot
}

export function Badge({ kind, at, run, marks }: BadgeProps) {
  // Off duty's z's say it where glyphs show; its grey dot is only for the small sizes that hide them.
  if (!kind || (kind === "off" && marks)) return null;
  const place = `translate(${one(at[0])} ${one(at[1])})`;
  if (kind === "spark") {
    return (
      <g className="robot__badge robot__badge--spark" transform={place} style={{ "--spark-run": `${one(run)}px` } as CSSProperties}
        aria-hidden="true">
        <path className="robot__spark" d={SPARK} />
      </g>
    );
  }
  return (
    <g className={`robot__badge robot__badge--${kind}`} transform={place} aria-hidden="true">
      <circle className="robot__badge-dot" r={DOT_R} />
      {marks ? <Mark kind={kind} /> : null}
    </g>
  );
}
