import type { CSSProperties } from "react";
import { cx } from "../../ui/cx";
import { LENS_EYE, type EyeStyle } from "./eyeStyles";
import { Glyphs, Zeds } from "./glyphs";
import type { EyePlace, ScreenGeometry } from "./screenbot";

// A Screenbot's face (docs/plans/2026-11-14-roost-screenbots.md; owner 2026-11-15, "black ones like Grok"):
// two solid dark capsule eyes on the screen, no pupil, no highlight, no mouth. The whole eye glances: look (the
// pointer, --ex/--ey, and the status's glance) → lens (the zoom and the status's shape) → clip. A glyph takes
// the eye's place, drawn dark on the screen, outside the clip. Two lids in the screen's own colour, scaled to the eye's height so every lid
// number is in lid units (-10.8 open, 0 shut), close over the lens like the screen closing over it: bt/bb
// blink, lt/lb set the status's shape. The colours are classes in robot.css.
const one = (value: number) => Number(value.toFixed(2));
const LID_W = 34;
const LID_H = 30;

interface EyeProps {
  place: EyePlace;
  style: EyeStyle;
  ids: FaceIds;
  glyphs: boolean;
}

export interface FaceIds {
  readonly clip: string; // the eye's own outline
}

function Lids({ style }: { style: EyeStyle }) {
  return (
    <g transform={`translate(0 ${one(style.mid)}) scale(1 ${one(style.hh / 10)})`}>
      <g className="robot__bt"><g className="robot__lt">
        <rect className="robot__lid robot__lid--top" x={-LID_W / 2} y={-LID_H} width={LID_W} height={LID_H} />
      </g></g>
      <g className="robot__bb"><g className="robot__lb">
        <rect className="robot__lid robot__lid--bottom" x={-LID_W / 2} y="0" width={LID_W} height={LID_H} />
      </g></g>
    </g>
  );
}

function Eye({ place, style, ids, glyphs }: EyeProps) {
  const vars = { "--side": place.side, "--pkx": style.pkx, "--pky": style.pky } as CSSProperties;
  return (
    <g className={cx("robot__eye", place.side < 0 ? "robot__eye--l" : "robot__eye--r")} style={vars}
      transform={`translate(${one(place.x)} ${one(place.y)}) scale(${one(place.k)})`}>
      <g className="robot__look">
        <g className="robot__lens">
          <path className="robot__sclera" d={style.d} />
          <g clipPath={`url(#${ids.clip})`}><Lids style={style} /></g>
        </g>
        <path className="robot__happy robot__ink-line" d="M-6 3.4Q0 -5.6 6 3.4" strokeWidth="3.2" />
        {glyphs ? <Glyphs style={style} side={place.side} /> : null}
      </g>
    </g>
  );
}

/** The two lens eyes, and the z's when glyphs show. */
export function Face({ geometry, ids, glyphs }: { geometry: ScreenGeometry; ids: FaceIds; glyphs: boolean }) {
  return (
    <g className="robot__face">
      {geometry.eyes.map((place) => <Eye key={place.side} place={place} style={LENS_EYE} ids={ids} glyphs={glyphs} />)}
      {glyphs ? <Zeds x={geometry.z[0]} y={geometry.z[1]} /> : null}
    </g>
  );
}

/** The defs a face needs: its eye clip, once per robot. */
export function FaceDefs({ ids }: { ids: FaceIds }) {
  return <clipPath id={ids.clip}><path d={LENS_EYE.clip} /></clipPath>;
}
