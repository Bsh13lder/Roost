import type { ReactElement } from "react";
import type { BotRole } from "../../api/types";
import type { ScreenGeometry } from "./screenbot";

// Role emblems: a small, clean mark on a Screenbot's stand (docs/plans/2026-11-14-roost-screenbots.md), never
// on the screen, which holds the eyes and the status badge. The plate is the bot's colour, lighter, and the
// mark on it a deeper shade of the same; no glow. Drawn on a 10-unit box and scaled to EMBLEM_SIZE. Below
// EMBLEM_MIN_PX only the screen and the colour remain.
export const EMBLEM_MIN_PX = 32;
const EMBLEM_SIZE = 6;
const BOX = 10;

const one = (value: number) => Number(value.toFixed(2));

function TasksMark() {
  return (
    <>
      <rect className="robot__emblem-plate" x="-5" y="-4" width="10" height="8" rx="2" />
      <path className="robot__emblem-mark" d="M-2.6 .1L-.7 2L2.8 -1.8" strokeWidth="1.5" />
    </>
  );
}

function MoneyMark() {
  return (
    <>
      <circle className="robot__emblem-plate" r="4.6" />
      <circle className="robot__emblem-mark" r="3.1" strokeWidth=".8" />
      <path className="robot__emblem-mark" d="M0 -1.7V1.7" strokeWidth="1.3" />
    </>
  );
}

function SocialMark() {
  return (
    <>
      <path className="robot__emblem-plate"
        d="M-3 -4H3A2 2 0 0 1 5 -2V.4A2 2 0 0 1 3 2.4H-.4L-3 4.6V2.4A2 2 0 0 1 -5 .4V-2A2 2 0 0 1 -3 -4Z" />
      {[-2, 0, 2].map((x) => <circle key={x} className="robot__emblem-dot" cx={x} cy="-.8" r=".75" />)}
    </>
  );
}

function ResearchMark() {
  return (
    <>
      <path className="robot__emblem-plate" d="M-3.8 -4.8H1.4L3.8 -2.4V4.8H-3.8Z" />
      <path className="robot__emblem-mark" d="M1.4 -4.8V-2.4H3.8M-2.1 -.6H2.1M-2.1 1.4H2.1M-2.1 3.2H.8" strokeWidth=".8" />
    </>
  );
}

function WriterMark() {
  return (
    <>
      <path className="robot__emblem-plate" d="M0 4.9L3.5 -.4L1.9 -4.6H-1.9L-3.5 -.4Z" />
      <path className="robot__emblem-mark" d="M0 4.4V.6" strokeWidth=".8" />
      <circle className="robot__emblem-dot" cy="-.1" r=".95" />
    </>
  );
}

function CodeMark() {
  return <path className="robot__emblem-mark robot__emblem-mark--light" d="M-2.3 -2.2L-4.5 0L-2.3 2.2M2.3 -2.2L4.5 0L2.3 2.2M.9 -2.8L-.9 2.8" strokeWidth="1.4" />;
}

function SeoMark() {
  return (
    <>
      <path className="robot__emblem-mark robot__emblem-mark--light" d="M2.1 2.1L4.6 4.6" strokeWidth="1.9" />
      <circle className="robot__emblem-plate" r="3.2" />
      <circle className="robot__emblem-glass" r="2" />
    </>
  );
}

const MARKS: Readonly<Record<Exclude<BotRole, "general">, () => ReactElement>> = {
  tasks: TasksMark, code: CodeMark, seo: SeoMark, money: MoneyMark, social: SocialMark, research: ResearchMark,
  writer: WriterMark,
};

/** Where the emblem sits: the middle of the stand, or between the TV's legs. */
function placeOf({ stand }: ScreenGeometry): { x: number; y: number } {
  const x0 = Math.min(...stand.map((part) => part.x));
  const x1 = Math.max(...stand.map((part) => part.x + part.w));
  const y0 = Math.min(...stand.map((part) => part.y));
  const y1 = Math.max(...stand.map((part) => part.y + part.h));
  return { x: (x0 + x1) / 2, y: (y0 + y1) / 2 };
}

export function RoleEmblem({ role, geometry }: { role: BotRole; geometry: ScreenGeometry }) {
  if (role === "general") return null;
  const Mark = MARKS[role];
  const { x, y } = placeOf(geometry);
  return (
    <g className={`robot__emblem robot__emblem--${role}`} data-role={role} aria-hidden="true"
      transform={`translate(${one(x)} ${one(y)}) scale(${one(EMBLEM_SIZE / BOX)})`}>
      <Mark />
    </g>
  );
}
