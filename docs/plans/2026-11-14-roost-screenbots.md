# Screenbots: every bot is a screen (owner, 2026-11-14)

The owner picked logo B of the checkup ("I like B, it's amazing"), its version 2 colours for the mark
(light screen, dark eyes, light-blue pupils, amber stand), and then "Bots become screens": every bot looks
like the mark in its own colour, with the five statuses as emotions.

## What stays

Everything that makes a bot feel alive stays as it is and only changes the body it draws on:
the statuses as moments (`web/src/components/robot/moments.ts`: rest · onit · ask · stuck · off), the lids,
the glyphs, the one-off events (created, done, msg, stuck, poke, idle life), the eyes that follow the pointer
(`useLookAt`), Calm robots and `prefers-reduced-motion` (no motion, every state still readable), the main
bot's star, the role emblem, and a bot's uploaded picture. Stored avatars do not change: `shape`, `color`,
`badge`, `screen`, `role` and `picture` are read as today, so no migration and no server change.

## The body

On the mark's 96-unit grid (`RoostMark`): a rounded screen, two lens eyes on it, and a stand under it.

- **Screen**: the bot's own colour (`avatar.color`), a hairline edge (`--avatar-outline` on light colours).
- **Eyes**: dark lens rings (`--lens-visor`/`Tokens.lensVisor`) with light pupils (`--lens-sclera` white,
  a highlight dot), the same eye geometry as the mark (r 11, pupil r 5). The lids are drawn in the
  screen's colour over the eye, so a lid looks like the screen closing over it.
- **Stand**: a short pill under the screen, the bot's colour darkened (or `--lens-ink` on light colours),
  never the amber of the brand (the amber stand marks Roost itself).
- **Picture**: an uploaded picture fills the screen (rounded, clipped); the eyes hide, the stand stays.
- **Star / emblem**: the main bot's star sits on the screen's top-right corner; the role emblem on the
  stand.

### Six screens for the eighteen shapes

The eighteen `LENSBOT_SHAPES` stay the stored values (and every legacy shape keeps mapping to one through
`LEGACY_SHAPE_TO_LENSBOT`). Each maps to one of six screens, three shapes each, in one table per client:

| Screen  | Look                                            | Shapes                    |
|---------|-------------------------------------------------|---------------------------|
| monitor | the mark: 76×56, corner 14                       | mochi, loaf, gumdrop      |
| square  | 62×58, corner 16                                 | pebble, bun, acorn        |
| wide    | 84×48, corner 12                                 | marsh, dumpling, muffs    |
| tall    | 52×66, corner 14 (a phone on a stand)            | squish, cub, sprout       |
| tv      | 72×54, corner 22, two short legs for the stand   | cheeky, tower, helmet     |
| antenna | the monitor with a short antenna and a ball      | bell, puck, pod           |

The Edit look picker shows the six screens (each shape keeps its label; the picker groups or simply shows
the eighteen drawn as their screens — the client's choice, both store the same values).

## The five emotions (and the sign-in wait)

Each state differs in shape or colour, not motion alone, so it reads at 24 px and with Calm robots on.

| Status | Eyes and lids | Badge / glyph | Motion |
|---|---|---|---|
| Resting | fully open (owner, 2026-11-15: a quarter lid read as sleepy or cross), bigger pupils (r 6) | none | a slow breath (scale ~1.03, ~3.6 s) |
| On it | open, pupils scanning left–right | a small spark orbiting the screen's top edge (`--status-on-it`) | scan ~1.1 s, the spark turns |
| Asking you | wide, pupils up toward you | a "?" dot on the top-right corner (`--status-asking`) | a small nod every ~1.8 s |
| Stuck | sad (one lid droops), pupils tinted `--status-stuck` | an "!" dot (`--status-stuck`) | still |
| Off duty | closed (lines) | the z's | none; the whole bot at ~55% opacity |
| Waiting for sign-in | like Asking you | the dot in `--status-sign-in` (calm blue), never the red | the nod |

Below 32 px the badge stays (a solid dot) even where glyphs hide today, so the sidebar's small avatars
still say which state a bot is in.

## Where

- Web: `web/src/components/robot/` (`lensbot.ts` geometry → screens, `RobotFace.tsx`, `robot.css`,
  `robot-keyframes.css`, `avatar.css`), the avatar editor, colours only from `tokens.css`.
- Phone: `mobile/lib/widgets/lens_*.dart` and `lensbot.dart` (the painter and its PNG for a bot's
  notification face), colours only from `Tokens`.
- Tests change only where they pinned the old body; every status, event and the reduced-motion rule keep
  their tests.

## Grok-style eyes (owner, 2026-11-15: "black ones like Grok", "that is perfect")

The lens eyes became solid dark capsules (`--lens-visor`/`Tokens.lensVisor`; on the web 4.6 × 10 eye units,
on the phone 0.46 × the eye radius across), with no pupil and no highlight; the whole eye glances (the
pointer, Asking you's look up, On it's side-to-side glance). Each status is a shape: Resting open, On it
narrowed (scale 1 × 0.72) and glancing, Asking you widened (1.1), Stuck shorter (0.82) with the tops leaning
out about 12°, Off duty flat lines; a glyph takes the eye's place, drawn dark on the screen. The phone's Home
avatars (the bots' row and the chat list) move while a bot is On it or Asking you, and stay still otherwise.
Roost's mark has the same capsule eyes (11 × 24 on its grid, no pupils; web, favicon, phone, launcher and notification icons).

## Each status's own loop (owner, 2026-11-15: "more emotions and movement, like Grok's bot")

Motion only when it is allowed (not Calm robots, not reduced motion); every state still reads standing still.
Resting breathes, blinks and now and then looks left and right; On it reads along in steps, bobs as it
works and stops to think with a tilt and a look up; Asking you nods and tilts its head both ways, curious;
Stuck (struggling) looks down, shakes its head and slumps; Off duty breathes slowly in its sleep. All good:
when a run finishes, both eyes turn to happy arcs (^ ^) and the bot hops (the web's `done` event; on the
phone, a bot going from On it or Asking you to Resting). Web: `robot-idle-look`, `robot-read`,
`robot-work-bob`, `robot-think-tilt`, `robot-curious-tilt`, `robot-struggle`, `robot-sleep` and `.robot__happy`;
phone: `moodMotion` (`MoodMotion.dx`, `tilt`, `blink`), `LensbotPainter.happy`, and `LensbotAvatar.stillAtRest`
on Home (moves while it works, asks or struggles, and for the happy hop).

