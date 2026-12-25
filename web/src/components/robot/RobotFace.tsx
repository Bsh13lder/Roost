import { useCallback, useEffect, useId, useMemo, useRef, useState, type CSSProperties } from "react";
import type { BotRole, LensbotShape } from "../../api/types";
import { cx } from "../../ui/cx";
import { Badge } from "./badge";
import { EMBLEM_MIN_PX, RoleEmblem } from "./emblem";
import { Face, FaceDefs } from "./eyes";
import { LIVE_OVER_PX } from "./lookAt";
import {
  EVENT_MS, badgeFor, glyphFor, lidsFor, type RobotDoing, type RobotEventIn, type RobotMoment,
} from "./moments";
import { isLight, shade, tint } from "./palette";
import { CENTER_X, GROUND, SHADOW_Y, VIEW, screenGeometry, screenOf, type Point, type ScreenGeometry } from "./screenbot";
import { useLookAt } from "./useLookAt";
import { useMorph } from "./useMorph";

const one = (value: number) => Number(value.toFixed(2));
const BLINK_SECONDS: readonly [number, number] = [5.2, 8];
const BLINK_SPREAD_SECONDS = 6;
const IDLE_SPREAD_SECONDS = 4;
const STAND_TINT = 0.4; // the stand: the bot's colour lightened, so it reads on the dark page like the mark's
// The bot's colour, mixed: the Created pulse, and the role emblem's plate and mark.
const TONES: ReadonlyArray<readonly [string, "tint" | "shade", number]> = [
  ["--bot-pulse", "tint", 0.5], ["--bot-emblem", "tint", 0.55], ["--bot-emblem-ink", "shade", 0.42],
];

export interface RobotFaceProps {
  shape: LensbotShape;
  color: string; // "#RRGGBB"
  role?: BotRole; // the job's emblem; general wears none
  moment?: RobotMoment; // the status's emotion
  signIn?: boolean; // a Stuck bot waiting for you to sign in: Asking you's face with the calm sign-in dot
  star?: boolean; // the main bot
  size?: number; // px
  title?: string; // the accessible name; without one the drawing is hidden from assistive tech
  still?: boolean; // no motion: the user prefers reduced motion
  picture?: string | null; // the bot's own picture, filling the screen
  pictureEyes?: boolean; // the eyes on top of the picture (off by default)
  event?: RobotEventIn | null; // a keyed event that plays once
  thinking?: boolean; // a run has started and no text has come yet
  control?: boolean; // waiting for you to take control: a hand in its eye
  poke?: boolean; // a click squishes it: the panel hero and the pinned tiles (never a focus stop of its own)
  doing?: RobotDoing | null; // working: the eyes act out what it is doing (robot-doing.css)
  className?: string;
}

// The first and last frames spread a team's blinks and bobs so they never move in step.
function useSpread() {
  return useState(() => ({
    "--blink-dur": `${one(BLINK_SECONDS[0] + Math.random() * (BLINK_SECONDS[1] - BLINK_SECONDS[0]))}s`,
    "--blink-delay": `${one(-Math.random() * BLINK_SPREAD_SECONDS)}s`,
    "--idle-delay": `${one(-Math.random() * IDLE_SPREAD_SECONDS)}s`,
  }))[0];
}

// A keyed event plays once, for its length; the same key again does nothing.
function usePlayedEvent(event: RobotEventIn | null | undefined) {
  const [playing, setPlaying] = useState<RobotEventIn["name"] | null>(null);
  const lastKey = useRef<number | null>(null);
  const name = event?.name;
  const key = event?.key;
  useEffect(() => {
    if (!name || key === undefined || key === lastKey.current) return undefined;
    lastKey.current = key;
    setPlaying(name);
    const timer = setTimeout(() => setPlaying(null), EVENT_MS[name]);
    return () => clearTimeout(timer);
  }, [name, key]);
  return playing;
}

function usePoke(enabled: boolean): [boolean, () => void] {
  const [poked, setPoked] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => { if (timer.current !== null) clearTimeout(timer.current); }, []);
  const poke = useCallback(() => {
    if (!enabled) return;
    setPoked(true);
    if (timer.current !== null) clearTimeout(timer.current);
    timer.current = setTimeout(() => setPoked(false), EVENT_MS.poke);
  }, [enabled]);
  return [poked, poke];
}

function Star({ at }: { at: Point }) {
  const points = Array.from({ length: 10 }, (_, i) => {
    const angle = -Math.PI / 2 + (i * Math.PI) / 5;
    const radius = i % 2 ? 2.4 : 5.4;
    return `${one(at[0] + Math.cos(angle) * radius)} ${one(at[1] + Math.sin(angle) * radius)}`;
  });
  return <g className="robot__star"><path className="robot__star-mark" d={`M${points.join("L")}Z`} /></g>;
}

/** The stand (or the TV's legs) and the antenna: what holds the screen up. */
function Stand({ geometry }: { geometry: ScreenGeometry }) {
  const { antenna } = geometry;
  return (
    <>
      {geometry.stand.map((part) => (
        <rect key={part.x} className="robot__stand" x={part.x} y={part.y} width={part.w} height={part.h} rx={part.r} />
      ))}
      {antenna ? (
        <g className="robot__antenna">
          <path className="robot__antenna-stalk" d={`M${antenna.x} ${one(antenna.y0)}V${one(antenna.y1)}`} />
          <circle className="robot__antenna-ball" cx={antenna.x} cy={one(antenna.y0)} r={antenna.r} />
        </g>
      ) : null}
    </>
  );
}

function Screen({ geometry, clip, picture }: { geometry: ScreenGeometry; clip: string; picture: string | null }) {
  const { screen, d } = geometry;
  if (!picture) return <path className="robot__screen" d={d} />;
  return (
    <>
      <image className="robot__picture" href={picture} x={screen.x} y={screen.y} width={screen.w} height={screen.h}
        preserveAspectRatio="xMidYMid slice" clipPath={`url(#${clip})`} />
      <path className="robot__rim" d={d} />
    </>
  );
}

function cssVars(color: string, light: boolean, spread: Record<string, string>): CSSProperties {
  const vars: Record<string, string> = { "--bot": color, "--oy": `${one(GROUND)}px`, ...spread };
  for (const [name, kind, amount] of TONES) vars[name] = kind === "tint" ? tint(color, amount) : shade(color, amount);
  if (!light) vars["--bot-stand"] = tint(color, STAND_TINT); // a light screen's stand is ink (robot.css)
  return vars as CSSProperties;
}

/** Where the badge sits and which way the spark runs: the top-right corner, or the top-left beside a star. */
function badgePlace({ screen, corner }: ScreenGeometry, star: boolean): { at: Point; run: number } {
  const run = screen.w - screen.r * 2;
  return star ? { at: [screen.x, screen.y], run: -run } : { at: corner, run };
}

// A Screenbot (docs/plans/2026-11-14-roost-screenbots.md): one stateful SVG. data-moment is its emotion,
// data-wait the sign-in wait, data-face its lids, data-g the glyph in its eyes, the badge its status at any
// size, a class an event in flight; robot.css holds every colour and motion. Groups, outside in: pose (the
// status's posture), float (the idle breath), evt (events), lean (the pointer tilt and hover). The shared
// pointer loop (lookAt.ts) moves the eyes of a live robot: one drawn larger than 32 px, with its eyes
// showing. Glyphs and the badge's mark show above 32 px; the role emblem from 32 px up.
export function RobotFace({
  shape, color, role = "general", moment = "rest", signIn = false, star = false, size = 96, title, still = false,
  picture = null, pictureEyes = false, event = null, thinking = false, control = false, poke = false, doing = null, className,
}: RobotFaceProps) {
  const ref = useRef<SVGSVGElement>(null);
  const id = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const kind = screenOf(shape);
  const target = useMemo(() => screenGeometry(kind), [kind]);
  const face = !picture || pictureEyes;
  const big = size > LIVE_OVER_PX;
  const live = big && face && !still;
  const { geometry, morphing } = useMorph(target, live);
  const spread = useSpread();
  const playing = usePlayedEvent(event);
  const [poked, doPoke] = usePoke(poke);
  useLookAt(ref, live);
  const waiting = signIn && moment === "stuck";
  const shown: RobotMoment = waiting ? "ask" : moment;
  const state = { moment: shown, playing, thinking, poked, control, doing };
  const light = isLight(color);
  const ids = { clip: `robot-clip-${id}`, eyeClip: `robot-eye-${id}` };
  const badge = badgePlace(geometry, star);
  const a11y = title ? { role: "img", "aria-label": title } : { "aria-hidden": true, focusable: false };
  const classes = cx("robot", live ? "robot--live" : "robot--xs", still && "robot--still", light && "robot--light",
    morphing && "robot--morph", poked && "robot--poked", playing && `robot--ev-${playing}`, thinking && "robot--ev-think", className);
  return (
    <svg ref={ref} className={classes} width={size} height={size} viewBox={`0 0 ${VIEW} ${VIEW}`}
      data-shape={shape} data-body={kind} data-role={role} data-moment={shown} data-wait={waiting ? "sign-in" : undefined}
      data-doing={doing ?? undefined} data-face={lidsFor(state)} data-g={glyphFor(state)} data-ey={one(geometry.eyeY)}
      style={cssVars(color, light, spread)} onClick={poke ? doPoke : undefined} {...a11y}>
      <defs>
        <clipPath id={ids.clip}><path d={geometry.d} /></clipPath>
        {face ? <FaceDefs ids={{ clip: ids.eyeClip }} /> : null}
      </defs>
      <ellipse className="robot__shadow" cx={CENTER_X} cy={SHADOW_Y} rx={one(geometry.screen.w * 0.36)} ry="1.4" />
      <g className="robot__pose"><g className="robot__float"><g className="robot__evt">
        <ellipse className="robot__pulse" cx={CENTER_X} cy={geometry.cy} rx={one(geometry.screen.w / 2 + 1.5)} ry={one(geometry.screen.h / 2 + 1.5)} />
        <g className="robot__lean"><g className="robot__body">
          <Stand geometry={geometry} />
          <Screen geometry={geometry} clip={ids.clip} picture={picture} />
          {size >= EMBLEM_MIN_PX && !picture ? <RoleEmblem role={role} geometry={geometry} /> : null}
          {face ? <Face geometry={geometry} ids={{ clip: ids.eyeClip }} glyphs={big} /> : null}
          <Badge kind={badgeFor(shown, waiting)} at={badge.at} run={badge.run} marks={big} />
        </g></g>
      </g></g></g>
      {star ? <Star at={geometry.corner} /> : null}
    </svg>
  );
}
