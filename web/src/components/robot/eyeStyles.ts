// The Screenbots' lens eye (docs/plans/2026-11-14-roost-screenbots.md): the mark's eye, a dark ring of radius 11
// on its 96-unit grid with a light pupil of radius 5, drawn in eye units (ten across the half width) and
// scaled onto the screen. top/bot: the ring's extent; hw: its half width; pr/py: the pupil's radius and
// offset; pkx/pky: how far the pupil travels; gs: the glyph scale. The lids and glyphs clip to `clip`.
export interface EyeStyle {
  readonly d: string;
  readonly clip: string;
  readonly top: number;
  readonly bot: number;
  readonly hw: number;
  readonly pr: number;
  readonly py: number;
  readonly pkx: number;
  readonly pky: number;
  readonly gs: number;
  readonly ring: boolean;
  readonly mid: number; // the middle of the eye, top to bottom
  readonly hh: number; // its half height
}

const RADIUS = 10;
const MARK_EYE_R = 11;
// A bot's pupil is bigger than the mark's 5: a small light dot in a dark lens read as a blank stare.
const BOT_PUPIL_R = 6;

// The eye is a capsule: CAPSULE_HW across and the full RADIUS tall, its ends round.
const CAPSULE_HW = 4.6;
const capsule = (w: number, h: number) =>
  `M${-w} ${w - h}A${w} ${w} 0 0 1 ${w} ${w - h}V${h - w}A${w} ${w} 0 0 1 ${-w} ${h - w}Z`;

export const LENS_EYE: EyeStyle = {
  d: capsule(CAPSULE_HW, RADIUS),
  clip: capsule(CAPSULE_HW, RADIUS),
  top: -RADIUS,
  bot: RADIUS,
  hw: RADIUS,
  pr: (RADIUS * BOT_PUPIL_R) / MARK_EYE_R,
  py: 0,
  pkx: 2.6,
  pky: 2.6,
  gs: 0.95,
  ring: false,
  mid: 0,
  hh: RADIUS,
};
