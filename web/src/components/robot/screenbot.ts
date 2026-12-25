// Screenbots (owner, 2026-11-14; docs/plans/2026-11-14-roost-screenbots.md): every bot is Roost's mark in its
// own colour, a rounded screen with two lens eyes on it and a stand under it. The numbers are the mark's
// (components/brand/RoostMark.tsx, a 96-unit grid) and are halved onto the robot's 48-unit view. The
// eighteen stored shapes stay the stored values; each one draws as one of six screens, three shapes each.
import type { LensbotShape } from "../../api/types";
import { LENS_EYE } from "./eyeStyles";

export type ScreenKind = "monitor" | "square" | "wide" | "tall" | "tv" | "antenna";

export const SCREEN_KINDS: readonly ScreenKind[] = ["monitor", "square", "wide", "tall", "tv", "antenna"];

export const SCREEN_LABELS: Readonly<Record<ScreenKind, string>> = {
  monitor: "Monitor", square: "Square", wide: "Wide", tall: "Tall", tv: "TV", antenna: "Antenna",
};

// The plan's table: three shapes for each screen, in the order the picker lists them.
export const SHAPE_SCREEN: Readonly<Record<LensbotShape, ScreenKind>> = {
  mochi: "monitor", loaf: "monitor", gumdrop: "monitor",
  pebble: "square", bun: "square", acorn: "square",
  marsh: "wide", dumpling: "wide", muffs: "wide",
  squish: "tall", cub: "tall", sprout: "tall",
  cheeky: "tv", tower: "tv", helmet: "tv",
  bell: "antenna", puck: "antenna", pod: "antenna",
};

export const screenOf = (shape: LensbotShape): ScreenKind => SHAPE_SCREEN[shape] ?? "monitor";

export const VIEW = 48;
const UNIT = VIEW / 96; // the mark's grid onto the view
export const CENTER_X = VIEW / 2;
// On the mark's grid: every screen's bottom edge, the stand under it, the eyes, the TV's legs, the antenna.
const SCREEN_BOTTOM = 72;
const STAND = { y: 76, w: 20, h: 5 } as const;
const EYE = { dx: 12, r: 11 } as const;
const LEGS = { dx: 14, w: 6, h: 8, y: 73 } as const;
const ANTENNA = { stalk: 8, ball: 3.5 } as const;
export const GROUND = (STAND.y + STAND.h) * UNIT;
export const SHADOW_Y = GROUND + 1.5;

const SIZES: Readonly<Record<ScreenKind, { w: number; h: number; r: number }>> = {
  monitor: { w: 76, h: 56, r: 14 },
  square: { w: 62, h: 58, r: 16 },
  wide: { w: 84, h: 48, r: 12 },
  tall: { w: 52, h: 66, r: 14 },
  tv: { w: 72, h: 54, r: 22 },
  antenna: { w: 76, h: 56, r: 14 },
};

export type Point = readonly [number, number];

export interface Rect {
  readonly x: number;
  readonly y: number;
  readonly w: number;
  readonly h: number;
  readonly r: number;
}

export interface Box {
  readonly x0: number;
  readonly x1: number;
  readonly y0: number;
  readonly y1: number;
  readonly w: number;
  readonly h: number;
}

export interface EyePlace {
  readonly x: number;
  readonly y: number;
  readonly k: number; // eye units to view units
  readonly side: -1 | 1;
}

export interface Antenna {
  readonly x: number;
  readonly y0: number; // the ball's centre
  readonly y1: number; // where the stalk meets the screen
  readonly r: number;
}

/** Everything one Screenbot draws, in view units. */
export interface ScreenGeometry {
  readonly kind: ScreenKind;
  readonly screen: Rect;
  readonly d: string;
  readonly box: Box;
  readonly cy: number;
  readonly eyeY: number;
  readonly eyes: readonly EyePlace[];
  readonly stand: readonly Rect[];
  readonly antenna: Antenna | null;
  readonly corner: Point; // the screen's top-right corner: the star, the status badge
  readonly z: Point; // where the Off duty z's drift up from
}

const two = (value: number) => Number(value.toFixed(2));
const half = (value: number) => two(value * UNIT);

export function roundRect(x: number, y: number, w: number, h: number, radius: number): string {
  const r = Math.min(radius, w / 2, h / 2);
  return `M${two(x + r)} ${two(y)}H${two(x + w - r)}A${two(r)} ${two(r)} 0 0 1 ${two(x + w)} ${two(y + r)}`
    + `V${two(y + h - r)}A${two(r)} ${two(r)} 0 0 1 ${two(x + w - r)} ${two(y + h)}H${two(x + r)}`
    + `A${two(r)} ${two(r)} 0 0 1 ${two(x)} ${two(y + h - r)}V${two(y + r)}A${two(r)} ${two(r)} 0 0 1 ${two(x + r)} ${two(y)}Z`;
}

const pathOf = ({ x, y, w, h, r }: Rect) => roundRect(x, y, w, h, r);

function standOf(kind: ScreenKind): Rect[] {
  if (kind !== "tv") {
    return [{ x: CENTER_X - half(STAND.w / 2), y: half(STAND.y), w: half(STAND.w), h: half(STAND.h), r: half(STAND.h / 2) }];
  }
  const legH = STAND.y + STAND.h - LEGS.y;
  return ([-1, 1] as const).map((side) => ({
    x: CENTER_X + side * half(LEGS.dx) - half(LEGS.w / 2), y: half(LEGS.y), w: half(LEGS.w), h: half(legH), r: half(LEGS.w / 2),
  }));
}

/** The pieces that place the eyes, the corner and the z's on a screen. */
function faceOf(screen: Rect): Pick<ScreenGeometry, "cy" | "eyeY" | "eyes" | "corner" | "z" | "box"> {
  const cy = two(screen.y + screen.h / 2);
  const k = (EYE.r * UNIT) / LENS_EYE.hw;
  const eyes: EyePlace[] = ([-1, 1] as const).map((side) => ({ x: two(CENTER_X + side * EYE.dx * UNIT), y: cy, k, side }));
  const corner: Point = [two(screen.x + screen.w), two(screen.y)];
  const z: Point = [two(screen.x + screen.w - 4), two(screen.y + 3.4)];
  const box: Box = { x0: screen.x, x1: screen.x + screen.w, y0: screen.y, y1: screen.y + screen.h, w: screen.w, h: screen.h };
  return { cy, eyeY: cy, eyes, corner, z, box };
}

function build(kind: ScreenKind): ScreenGeometry {
  const { w, h, r } = SIZES[kind];
  const screen: Rect = { x: CENTER_X - half(w / 2), y: half(SCREEN_BOTTOM - h), w: half(w), h: half(h), r: half(r) };
  const antenna = kind === "antenna"
    ? { x: CENTER_X, y0: half(SCREEN_BOTTOM - h - ANTENNA.stalk - ANTENNA.ball / 2), y1: screen.y, r: half(ANTENNA.ball) }
    : null;
  return { kind, screen, d: pathOf(screen), stand: standOf(kind), antenna, ...faceOf(screen) };
}

const cache = new Map<ScreenKind, ScreenGeometry>();

/** A screen's geometry, computed once for each. */
export function screenGeometry(kind: ScreenKind): ScreenGeometry {
  const known = cache.get(kind);
  if (known) return known;
  const geometry = build(kind);
  cache.set(kind, geometry);
  return geometry;
}

const mix = (a: number, b: number, t: number) => a + (b - a) * t;

/** Part way from `a` to `b` (the picker's morph): the screen tweens; the stand and antenna are already the new ones. */
export function blendGeometry(a: ScreenGeometry, b: ScreenGeometry, t: number): ScreenGeometry {
  if (t >= 1) return b;
  const screen: Rect = {
    x: two(mix(a.screen.x, b.screen.x, t)), y: two(mix(a.screen.y, b.screen.y, t)), w: two(mix(a.screen.w, b.screen.w, t)),
    h: two(mix(a.screen.h, b.screen.h, t)), r: two(mix(a.screen.r, b.screen.r, t)),
  };
  return { ...b, screen, d: pathOf(screen), ...faceOf(screen) };
}
