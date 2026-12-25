// @vitest-environment node
import { describe, expect, it } from "vitest";
import {
  CENTER_X, GROUND, SCREEN_KINDS, SCREEN_LABELS, SHAPE_SCREEN, VIEW, blendGeometry, screenGeometry, screenOf,
  type ScreenKind,
} from "../src/components/robot/screenbot";
import { LENS_EYE } from "../src/components/robot/eyeStyles";
import { AVATAR_SHAPES, LENSBOT_SHAPES, lensbotShape } from "../src/components/robot/look";

// Screenbots (docs/plans/2026-11-14-roost-screenbots.md): every bot is Roost's mark in its own colour, a rounded
// screen with two lens eyes on a stand, drawn on the mark's 96-unit grid halved onto the 48-unit view. The
// eighteen stored shapes map to six screens, three each.
const TABLE: Record<ScreenKind, { shapes: string[]; w: number; h: number; r: number }> = {
  monitor: { shapes: ["mochi", "loaf", "gumdrop"], w: 76, h: 56, r: 14 },
  square: { shapes: ["pebble", "bun", "acorn"], w: 62, h: 58, r: 16 },
  wide: { shapes: ["marsh", "dumpling", "muffs"], w: 84, h: 48, r: 12 },
  tall: { shapes: ["squish", "cub", "sprout"], w: 52, h: 66, r: 14 },
  tv: { shapes: ["cheeky", "tower", "helmet"], w: 72, h: 54, r: 22 },
  antenna: { shapes: ["bell", "puck", "pod"], w: 76, h: 56, r: 14 },
};
const HALF = 0.5;

describe("the six screens", () => {
  it("map the eighteen shapes, three each, as the plan's table says", () => {
    expect(SCREEN_KINDS).toEqual(Object.keys(TABLE));
    for (const [kind, { shapes }] of Object.entries(TABLE)) {
      for (const shape of shapes) expect(SHAPE_SCREEN[shape as keyof typeof SHAPE_SCREEN], shape).toBe(kind);
    }
    expect(Object.keys(SHAPE_SCREEN).sort()).toEqual([...LENSBOT_SHAPES].sort());
    expect(SCREEN_LABELS.tv).toBe("TV");
  });

  it("draw every stored shape, the old ghosts, heads and birds too, as one of the six", () => {
    for (const shape of AVATAR_SHAPES) expect(SCREEN_KINDS, shape).toContain(screenOf(lensbotShape(shape)));
    expect(screenOf(lensbotShape("monitor"))).toBe("antenna"); // the old head drew as a Bell
    expect(screenOf(lensbotShape("hexagon"))).toBe("monitor"); // unknown: the Mochi, the mark's own screen
  });

  it("have the table's sizes and corners, on the mark's grid halved", () => {
    for (const kind of SCREEN_KINDS) {
      const { w, h, r } = TABLE[kind];
      const { screen } = screenGeometry(kind);
      expect(screen.w, kind).toBeCloseTo(w * HALF);
      expect(screen.h, kind).toBeCloseTo(h * HALF);
      expect(screen.r, kind).toBeCloseTo(r * HALF);
      expect(screen.x + screen.w / 2, kind).toBeCloseTo(CENTER_X);
    }
  });

  it("the monitor is the mark itself: its screen, eyes and stand where RoostMark draws them", () => {
    const geometry = screenGeometry("monitor");
    expect(geometry.screen).toMatchObject({ x: 5, y: 8, w: 38, h: 28, r: 7 });
    expect(geometry.eyes.map((eye) => [eye.x, eye.y])).toEqual([[18, 22], [30, 22]]);
    expect(geometry.stand).toEqual([{ x: 19, y: 38, w: 10, h: 2.5, r: 1.25 }]);
  });

  it("every screen stays in the view, stands on the ground, and holds two lens eyes of the mark's size", () => {
    for (const kind of SCREEN_KINDS) {
      const { screen, eyes, stand, box, d } = screenGeometry(kind);
      expect(d, kind).toMatch(/^M.*Z$/);
      expect(box.x0, kind).toBeGreaterThanOrEqual(0);
      expect(box.x1, kind).toBeLessThanOrEqual(VIEW);
      expect(box.y0, kind).toBeGreaterThanOrEqual(0);
      expect(Math.max(...stand.map((part) => part.y + part.h)), kind).toBeCloseTo(GROUND);
      expect(eyes.map((eye) => eye.side), kind).toEqual([-1, 1]);
      for (const eye of eyes) {
        const radius = LENS_EYE.hw * eye.k;
        expect(radius, kind).toBeCloseTo(11 * HALF);
        expect(eye.x - radius, kind).toBeGreaterThan(screen.x);
        expect(eye.x + radius, kind).toBeLessThan(screen.x + screen.w);
        expect(eye.y - radius, kind).toBeGreaterThan(screen.y);
        expect(eye.y + radius, kind).toBeLessThan(screen.y + screen.h);
      }
    }
  });

  it("the TV stands on two short legs, the antenna screen wears an antenna, the others one pill", () => {
    expect(screenGeometry("tv").stand).toHaveLength(2);
    for (const kind of ["monitor", "square", "wide", "tall", "antenna"] as const) {
      expect(screenGeometry(kind).stand, kind).toHaveLength(1);
    }
    expect(screenGeometry("monitor").antenna).toBeNull();
    const { antenna, screen } = screenGeometry("antenna");
    expect(antenna).not.toBeNull();
    expect(antenna!.y1).toBeCloseTo(screen.y);
    expect(antenna!.y0 - antenna!.r).toBeGreaterThanOrEqual(0);
  });

  it("names its top-right corner for the star and the badge, and is computed once per screen", () => {
    const geometry = screenGeometry("wide");
    expect(geometry.corner).toEqual([geometry.screen.x + geometry.screen.w, geometry.screen.y]);
    expect(screenGeometry("wide")).toBe(geometry);
  });

  it("the lens eye is the mark's round ring, its pupil six elevenths of it (bigger than the mark's, a friendlier look)", () => {
    expect(LENS_EYE.d).toMatch(/^M.*Z$/);
    expect(LENS_EYE.hw).toBe(10);
    expect(LENS_EYE.hh).toBe(10);
    expect(LENS_EYE.pr).toBeCloseTo((10 * 6) / 11);
    expect(LENS_EYE.ring).toBe(false);
  });

  it("blends one screen into the next for the picker's morph, and ends on the second", () => {
    const a = screenGeometry("tall");
    const b = screenGeometry("wide");
    const half = blendGeometry(a, b, 0.5);
    expect(half.screen.w).toBeCloseTo((a.screen.w + b.screen.w) / 2);
    expect(half.screen.y).toBeCloseTo((a.screen.y + b.screen.y) / 2);
    expect(half.d).not.toBe(a.d);
    expect(half.d).not.toBe(b.d);
    expect(blendGeometry(a, b, 1)).toBe(b);
  });
});
