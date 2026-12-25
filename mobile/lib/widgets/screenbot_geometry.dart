// Screenbots (docs/plans/2026-11-14-roost-screenbots.md): every bot is drawn like Roost's mark, a
// rounded screen with two lens eyes and a stand, on the mark's 96-unit grid. The eighteen stored
// shapes map to six screens, three each; the web keeps the same table (lensbot.ts).
import 'dart:ui';

import 'lens_specs.dart';
import 'roost_mark.dart';

/// The grid every screenbot is drawn on (the mark's).
const screenbotGrid = roostMarkGrid;
const screenbotEyeRadius = roostMarkEyeRadius;
/// A bot's pupil is bigger than the mark's: a small light dot in a dark lens read as a blank stare.
const screenbotPupilRadius = 6.0;

/// Where the screen's bottom edge sits on every screen, so all stand on the same line.
const _screenBottom = 72.0;
const _centreX = 48.0;
const _eyeGap = 12.0; // each eye's centre from the screen's middle
const _legWidth = 5.0;
const _legHeight = 8.0;
const _legInset = 16.0;
const _antennaHeight = 8.0;
const _antennaBall = 3.5;

enum ScreenKind { monitor, square, wide, tall, tv, antenna }

/// The one table: which screen each of the eighteen shapes draws as.
const screenOfShape = <String, ScreenKind>{
  'mochi': ScreenKind.monitor, 'loaf': ScreenKind.monitor, 'gumdrop': ScreenKind.monitor,
  'pebble': ScreenKind.square, 'bun': ScreenKind.square, 'acorn': ScreenKind.square,
  'marsh': ScreenKind.wide, 'dumpling': ScreenKind.wide, 'muffs': ScreenKind.wide,
  'squish': ScreenKind.tall, 'cub': ScreenKind.tall, 'sprout': ScreenKind.tall,
  'cheeky': ScreenKind.tv, 'tower': ScreenKind.tv, 'helmet': ScreenKind.tv,
  'bell': ScreenKind.antenna, 'puck': ScreenKind.antenna, 'pod': ScreenKind.antenna,
};

/// Any stored shape (old ones through their Lensbot) as its screen; an unknown one is the monitor.
ScreenKind screenOf(String shape) => screenOfShape[lensbotShape(shape)] ?? ScreenKind.monitor;

/// The antenna: a short stalk from the screen's top and a ball on it.
typedef ScreenAntenna = ({Offset from, Offset to, Offset ball, double ballRadius});

class ScreenGeometry {
  const ScreenGeometry({
    required this.kind,
    required this.screen,
    required this.radius,
    required this.eyes,
    this.stand,
    this.legs = const [],
    this.antenna,
  });

  final ScreenKind kind;
  final Rect screen;
  final double radius;
  final List<Offset> eyes;

  /// The pill under the screen; the tv has [legs] instead.
  final Rect? stand;
  final List<Rect> legs;
  final ScreenAntenna? antenna;

  RRect get screenRRect => RRect.fromRectAndRadius(screen, Radius.circular(radius));

  /// Everything the screenbot covers (screen, stand or legs, antenna).
  Rect get bounds {
    var box = screen;
    if (stand != null) box = box.expandToInclude(stand!);
    for (final leg in legs) {
      box = box.expandToInclude(leg);
    }
    final a = antenna;
    if (a != null) box = box.expandToInclude(Rect.fromCircle(center: a.ball, radius: a.ballRadius));
    return box;
  }
}

const _sizes = <ScreenKind, (double w, double h, double r)>{
  ScreenKind.monitor: (76, 56, 14),
  ScreenKind.square: (62, 58, 16),
  ScreenKind.wide: (84, 48, 12),
  ScreenKind.tall: (52, 66, 14),
  ScreenKind.tv: (72, 54, 22),
  ScreenKind.antenna: (76, 56, 14),
};

final _cache = <ScreenKind, ScreenGeometry>{};

ScreenGeometry screenGeometry(ScreenKind kind) => _cache.putIfAbsent(kind, () => _build(kind));

ScreenGeometry _build(ScreenKind kind) {
  final (w, h, r) = _sizes[kind]!;
  final screen = Rect.fromLTWH(_centreX - w / 2, _screenBottom - h, w, h);
  final eyes = [
    Offset(_centreX - _eyeGap, screen.center.dy),
    Offset(_centreX + _eyeGap, screen.center.dy),
  ];
  final tv = kind == ScreenKind.tv;
  return ScreenGeometry(
    kind: kind,
    screen: screen,
    radius: r,
    eyes: eyes,
    stand: tv ? null : roostMarkStand,
    legs: tv ? [for (final sd in [-1.0, 1.0]) _leg(screen, sd)] : const [],
    antenna: kind == ScreenKind.antenna ? _antenna(screen) : null,
  );
}

Rect _leg(Rect screen, double side) => Rect.fromCenter(
      center: Offset(_centreX + side * _legInset, screen.bottom + _legHeight / 2 - 1),
      width: _legWidth,
      height: _legHeight,
    );

ScreenAntenna _antenna(Rect screen) {
  final from = Offset(_centreX, screen.top);
  final to = Offset(_centreX, screen.top - _antennaHeight);
  return (from: from, to: to, ball: to, ballRadius: _antennaBall);
}

/// Where a status badge sits: on the screen's top-right corner.
Offset badgeCentre(ScreenGeometry g) => Offset(g.screen.right - 3, g.screen.top + 3);

/// Where the main bot's star sits: the top-right corner, or the top-left while a badge holds it.
Offset starCentre(ScreenGeometry g, {required bool badgeOnCorner}) => badgeOnCorner
    ? Offset(g.screen.left + 3, g.screen.top + 3)
    : badgeCentre(g);
