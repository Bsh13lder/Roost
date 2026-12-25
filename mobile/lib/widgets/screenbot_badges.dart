import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../theme/tokens.dart';
import 'screenbot_geometry.dart';
import 'screenbot_mood.dart';

/// Below this many pixels a badge is a solid dot, its glyph left out, so a small avatar still says
/// its state (Screenbots: "below 32 px the badge stays").
const screenbotSmallPx = 32.0;

const _badgeRadius = 9.0;
const _dotRadius = 12.0;
const _sparkRadius = 6.0;
const _sparkDot = 8.0;
const _sparkFrom = 0.15, _sparkSpan = 0.7; // the share of the top edge the spark rides
const _glyphStroke = 2.4;
const _starRadius = 11.0;

/// The mood's badge: a spark on the top edge (On it), a dot with ? or ! on the corner, the z's
/// (Off duty). [small] draws every one as a solid dot.
void paintBadge(Canvas canvas, ScreenGeometry g, MoodLook look, MoodMotion motion, {required bool small}) {
  final colour = look.badge;
  if (colour == null) return;
  final paint = Paint()
    ..isAntiAlias = true
    ..color = colour;
  if (look.glyph == BadgeGlyph.spark) {
    final at = sparkCentre(g, motion.spark);
    small ? canvas.drawCircle(at, _sparkDot, paint) : canvas.drawPath(_spark(at), paint);
    return;
  }
  final at = badgeCentre(g);
  if (small) {
    canvas.drawCircle(at, _dotRadius, paint);
    return;
  }
  if (look.glyph == BadgeGlyph.zs) {
    _zs(canvas, at);
    return;
  }
  canvas.drawCircle(at, _badgeRadius, paint);
  look.glyph == BadgeGlyph.question ? _question(canvas, at) : _bang(canvas, at);
}

/// Where the On it spark is, [t] (0..1) along the screen's top edge.
Offset sparkCentre(ScreenGeometry g, double t) {
  final s = g.screen;
  final f = _sparkFrom + _sparkSpan * (0.5 - 0.5 * math.cos(2 * math.pi * t));
  return Offset(s.left + s.width * f, s.top);
}

Path _spark(Offset c) {
  final path = Path();
  for (var i = 0; i < 8; i++) {
    final r = i.isEven ? _sparkRadius : _sparkRadius * 0.38;
    final a = -math.pi / 2 + i * math.pi / 4;
    final p = c + Offset(r * math.cos(a), r * math.sin(a));
    i == 0 ? path.moveTo(p.dx, p.dy) : path.lineTo(p.dx, p.dy);
  }
  return path..close();
}

Paint get _ink => Paint()
  ..isAntiAlias = true
  ..style = PaintingStyle.stroke
  ..strokeCap = StrokeCap.round
  ..strokeWidth = _glyphStroke
  ..color = Tokens.lensInk;

void _question(Canvas canvas, Offset c) {
  final path = Path()
    ..moveTo(c.dx - 2.6, c.dy - 2.2)
    ..cubicTo(c.dx - 2.6, c.dy - 5.6, c.dx + 3, c.dy - 5.6, c.dx + 3, c.dy - 2.4)
    ..cubicTo(c.dx + 3, c.dy - 0.4, c.dx, c.dy - 0.2, c.dx, c.dy + 1.6);
  canvas.drawPath(path, _ink);
  canvas.drawCircle(c + const Offset(0, 4.6), 1.3, Paint()..color = Tokens.lensInk);
}

void _bang(Canvas canvas, Offset c) {
  canvas.drawLine(c + const Offset(0, -5), c + const Offset(0, 1.2), _ink);
  canvas.drawCircle(c + const Offset(0, 4.6), 1.3, Paint()..color = Tokens.lensInk);
}

/// Two small z's rising from the corner, in the light z colour.
void _zs(Canvas canvas, Offset c) {
  final ink = _ink..color = Tokens.lensZ;
  for (final (o, s) in [(const Offset(-4, 2), 4.0), (const Offset(3, -6), 3.0)]) {
    final p = c + o;
    canvas.drawPath(
        Path()
          ..moveTo(p.dx - s, p.dy - s)
          ..lineTo(p.dx + s, p.dy - s)
          ..lineTo(p.dx - s, p.dy + s)
          ..lineTo(p.dx + s, p.dy + s),
        ink..strokeWidth = s * 0.55);
  }
}

/// The main bot's star.
void paintStar(Canvas canvas, Offset c) {
  final path = Path();
  for (var i = 0; i < 10; i++) {
    final radius = i.isEven ? _starRadius : _starRadius * 0.45;
    final a = -math.pi / 2 + i * math.pi / 5;
    final p = Offset(c.dx + radius * math.cos(a), c.dy + radius * math.sin(a));
    i == 0 ? path.moveTo(p.dx, p.dy) : path.lineTo(p.dx, p.dy);
  }
  canvas.drawPath(path..close(), Paint()..color = Tokens.robotStar);
}
