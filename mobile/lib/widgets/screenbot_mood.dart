// The five statuses (and the sign-in wait) as a screenbot's emotions (Screenbots, 2026-11-14). Each
// one differs in shape or colour, never in motion alone, so it reads at 24 px and standing still.
import 'dart:math' as math;
import 'dart:ui';

import '../api/models.dart';
import '../theme/tokens.dart';

enum BotMood { resting, onIt, asking, stuck, offDuty, signIn }

/// The lead of a Stuck bot's status line while a Sign-in card waits (stuck_status_line).
const signInWaitLead = 'Waiting for you to sign in';

BotMood moodOf(BotStatus status, {String? activity}) => switch (status) {
      BotStatus.resting => BotMood.resting,
      BotStatus.onIt => BotMood.onIt,
      BotStatus.askingYou => BotMood.asking,
      BotStatus.offDuty => BotMood.offDuty,
      BotStatus.stuck =>
        (activity ?? '').startsWith(signInWaitLead) ? BotMood.signIn : BotMood.stuck,
    };

enum BadgeGlyph { none, spark, question, bang, zs }

/// A lid as how far down it reaches at the eye's left and right edge (0 open, 1 shut).
typedef Lid = (double, double);

class MoodLook {
  const MoodLook({
    this.lids = const [(0, 0), (0, 0)],
    this.pupil = Offset.zero,
    this.stretch = (1, 1),
    this.tilt = 0,
    this.badge,
    this.glyph = BadgeGlyph.none,
    this.closed = false,
    this.opacity = 1,
  });

  /// The left eye's lid, then the right's.
  final List<Lid> lids;

  /// Where the eyes look (pose units, as LensPose.pupil); the whole eye moves.
  final Offset pupil;

  /// How the capsule eyes are scaled across and tall: On it narrows them, Asking you widens them.
  final (double, double) stretch;

  /// Stuck: how far each eye's top leans out (radians; the left eye mirrored).
  final double tilt;
  final Color? badge;
  final BadgeGlyph glyph;

  /// Off duty: the eyes are closed lines.
  final bool closed;
  final double opacity;

  /// The badge on the screen's corner (the On it spark rides the top edge instead).
  bool get onCorner => glyph == BadgeGlyph.question || glyph == BadgeGlyph.bang || glyph == BadgeGlyph.zs;
}

const _open = (0.0, 0.0);
const _up = Offset(0, -3);
const _focused = (1.0, 0.72);
const _wide = (1.1, 1.1);
const _sad = (1.0, 0.82);
const _sadTilt = 0.21; // about 12°

const _looks = <BotMood, MoodLook>{
  // Resting is awake and friendly: eyes fully open (a lid across them read as sleepy or cross).
  BotMood.resting: MoodLook(),
  BotMood.onIt: MoodLook(stretch: _focused, badge: Tokens.statusOnIt, glyph: BadgeGlyph.spark),
  BotMood.asking: MoodLook(pupil: _up, stretch: _wide, badge: Tokens.statusAsking, glyph: BadgeGlyph.question),
  // Sad: the eyes shorter, their tops leaning out like drooping eyes.
  BotMood.stuck: MoodLook(
    pupil: Offset(0, 1.2),
    stretch: _sad,
    tilt: _sadTilt,
    badge: Tokens.statusStuck,
    glyph: BadgeGlyph.bang,
  ),
  BotMood.offDuty: MoodLook(
    lids: [_open, _open],
    badge: Tokens.statusOff,
    glyph: BadgeGlyph.zs,
    closed: true,
    opacity: 0.55,
  ),
  BotMood.signIn: MoodLook(pupil: _up, stretch: _wide, badge: Tokens.statusSignIn, glyph: BadgeGlyph.question),
};

MoodLook moodLook(BotMood mood) => _looks[mood]!;

/// How far a pose unit moves an eye on the 96-unit grid.
const pupilReach = 1.3;

/// One moment of a mood's motion: the whole bot's scale (from its stand), drop, sway and tilt, the
/// eyes' extra look and blink (0 open, 1 shut), and where the On it spark is along the screen's top
/// edge (0..1).
class MoodMotion {
  const MoodMotion({
    this.scale = 1,
    this.dy = 0,
    this.dx = 0,
    this.tilt = 0,
    this.pupil = Offset.zero,
    this.blink = 0,
    this.spark = _sparkRest,
  });

  static const still = MoodMotion();

  final double scale;
  final double dy;
  final double dx;

  /// Radians about the screen's middle.
  final double tilt;
  final Offset pupil;
  final double blink;
  final double spark;

  @override
  bool operator ==(Object other) =>
      other is MoodMotion &&
      other.scale == scale &&
      other.dy == dy &&
      other.dx == dx &&
      other.tilt == tilt &&
      other.pupil == pupil &&
      other.blink == blink &&
      other.spark == spark;

  @override
  int get hashCode => Object.hash(scale, dy, dx, tilt, pupil, blink, spark);
}

const _sparkRest = 0.3;
const _breathSeconds = 3.6;
const _breathDepth = 0.015; // scale reaches 1 + 2 × this = 1.03
const _blinkSeconds = 6.6;
const _blinkLength = 0.16;
const _lookSeconds = 13.2;
const _readSeconds = 2.2;
const _readReach = 2.6;
const _bobSeconds = 1.1;
const _bobDepth = 0.9;
const _thinkSeconds = 6.6;
const _thinkTilt = -0.1;
const _thinkLook = Offset(1.6, -2.2);
const _sparkSeconds = 2.2;
const _nodSeconds = 1.8;
const _nodDepth = 2.4;
const _nodShare = 0.25; // the nod takes the first quarter of each beat
const _curiousSeconds = 3.6;
const _curiousTilt = 0.13;
const _struggleSeconds = 4.4;
const _shakeShare = 0.2;
const _shakeReach = 1.6;
const _sleepSeconds = 6.6;

/// One cycle that every period above divides evenly, so a repeating controller never jumps.
const moodCycleSeconds = 39.6;

double _wave(double seconds, double period) => math.sin(2 * math.pi * seconds / period);

/// 0..1..0 over [from, to] of a beat (0..1), smooth, else 0.
double _hump(double beat, double from, double to) =>
    beat < from || beat > to ? 0 : math.sin(math.pi * (beat - from) / (to - from));

/// A quick blink every few seconds, in every waking mood.
double _blink(double seconds) => _hump((seconds % _blinkSeconds) / _blinkSeconds, 0, _blinkLength / _blinkSeconds);

/// The mood's motion [seconds] into its cycle: its own loop, so each status has a personality.
MoodMotion moodMotion(BotMood mood, double seconds) => switch (mood) {
      BotMood.resting => _resting(seconds),
      BotMood.onIt => _working(seconds),
      BotMood.asking || BotMood.signIn => _asking(seconds),
      BotMood.stuck => _struggling(seconds),
      BotMood.offDuty => _sleeping(seconds),
    };

/// Resting: a slow breath, a blink, and now and then a look left and right.
MoodMotion _resting(double seconds) {
  final beat = (seconds % _lookSeconds) / _lookSeconds;
  final look = _hump(beat, 0.62, 0.76) * -2.2 + _hump(beat, 0.78, 0.92) * 2.0;
  return MoodMotion(
    scale: 1 + _breathDepth * (1 - math.cos(2 * math.pi * seconds / _breathSeconds)),
    pupil: Offset(look, 0),
    blink: _blink(seconds),
  );
}

/// On it: the eyes read along in steps, the bot bobs as it works, and every few seconds stops to
/// think with a tilt and a look up.
MoodMotion _working(double seconds) {
  final read = (seconds % _readSeconds) / _readSeconds;
  final steps = (read * 4).floor().clamp(0, 3);
  final think = _hump((seconds % _thinkSeconds) / _thinkSeconds, 0.72, 0.95);
  return MoodMotion(
    dy: -_bobDepth * (0.5 + 0.5 * _wave(seconds, _bobSeconds)),
    tilt: _thinkTilt * think,
    pupil: Offset.lerp(Offset(-_readReach + steps * (2 * _readReach / 3), 0), _thinkLook, think)!,
    blink: _blink(seconds),
    spark: (seconds / _sparkSeconds) % 1,
  );
}

/// Asking you: a little nod, and the head tilting one way and the other, curious.
MoodMotion _asking(double seconds) {
  final beat = (seconds % _nodSeconds) / _nodSeconds;
  final nod = beat < _nodShare ? math.sin(math.pi * beat / _nodShare) : 0.0;
  return MoodMotion(
    dy: _nodDepth * nod,
    tilt: _curiousTilt * _wave(seconds, _curiousSeconds),
    blink: _blink(seconds),
  );
}

/// Stuck (struggling): a quick shake of the head, then a slump and a sigh.
MoodMotion _struggling(double seconds) {
  final beat = (seconds % _struggleSeconds) / _struggleSeconds;
  final shake = beat < _shakeShare ? math.sin(4 * math.pi * beat / _shakeShare) * (1 - beat / _shakeShare) : 0.0;
  final slump = _hump(beat, 0.4, 0.8);
  return MoodMotion(
    dx: _shakeReach * shake,
    tilt: 0.05 * shake,
    dy: 1.2 * slump,
    scale: 1 - 0.03 * slump,
    blink: _blink(seconds),
  );
}

/// Off duty: a slow, deep sleeping breath.
MoodMotion _sleeping(double seconds) =>
    MoodMotion(scale: 1 + 0.02 * (1 - math.cos(2 * math.pi * seconds / _sleepSeconds)), dy: 0.4);
