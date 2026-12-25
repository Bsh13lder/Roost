import 'package:flutter/material.dart';

import '../theme/tokens.dart';
import 'screenbot_geometry.dart';
import 'screenbot_mood.dart';

// Owner, 2026-11-15 ("black ones like Grok"): solid dark capsule eyes, no pupil, no highlight; the whole eye
// glances, and the status sets its shape (MoodLook.stretch, tilt) or closes it to a line.
const _capsuleHalfWidth = screenbotEyeRadius * 0.46;
const _capsuleHalfHeight = screenbotEyeRadius;
const _maxTravel = 3.4;
const _closedHalfWidth = 8.0;
const _closedStroke = 3.0;
const _blinkSquash = 0.88;
const _happyHalfWidth = 6.6;
const _happyRise = 9.0;

/// The screenbot's two eyes: dark capsules looking [look] (pose units), the lids drawn in the screen's
/// [screen] colour over them, or closed lines when the mood is [MoodLook.closed].
void paintEyes(Canvas canvas, ScreenGeometry g, MoodLook mood, Color screen,
    {Offset look = Offset.zero, double blink = 0, bool happy = false}) {
  for (var i = 0; i < g.eyes.length; i++) {
    final c = g.eyes[i];
    if (mood.closed) {
      _closed(canvas, c);
      continue;
    }
    if (happy) {
      _happy(canvas, c + _offset(look));
      continue;
    }
    final side = i == 0 ? -1.0 : 1.0;
    canvas.save();
    canvas.translate(c.dx, c.dy);
    canvas.translate(_offset(look).dx, _offset(look).dy);
    canvas.rotate(side * mood.tilt);
    canvas.scale(mood.stretch.$1, mood.stretch.$2 * (1 - _blinkSquash * blink));
    final eye = _capsule();
    canvas.drawRRect(eye, Paint()..color = Tokens.lensVisor);
    _lid(canvas, eye, mood.lids[i], screen);
    canvas.restore();
  }
}

Offset _offset(Offset look) {
  final o = look * pupilReach;
  final d = o.distance;
  return d <= _maxTravel ? o : o * (_maxTravel / d);
}

RRect _capsule() => RRect.fromRectAndRadius(
      Rect.fromCenter(center: Offset.zero, width: _capsuleHalfWidth * 2, height: _capsuleHalfHeight * 2),
      const Radius.circular(_capsuleHalfWidth),
    );

/// A lid: the screen's colour from above the eye down to a line [lid] of the way at each edge.
void _lid(Canvas canvas, RRect eye, Lid lid, Color screen) {
  final (left, right) = lid;
  if (left <= 0 && right <= 0) return;
  final r = eye.outerRect;
  final h = r.height;
  final path = Path()
    ..moveTo(r.left - 1, r.top - 1)
    ..lineTo(r.right + 1, r.top - 1)
    ..lineTo(r.right + 1, r.top + h * right)
    ..lineTo(r.left - 1, r.top + h * left)
    ..close();
  canvas.save();
  canvas.clipRRect(eye.inflate(0.5));
  canvas.drawPath(path, Paint()..color = screen);
  canvas.restore();
}

/// Off duty: each eye a closed line.
void _closed(Canvas canvas, Offset c) {
  canvas.drawLine(
      c.translate(-_closedHalfWidth, 0),
      c.translate(_closedHalfWidth, 0),
      Paint()
        ..strokeCap = StrokeCap.round
        ..strokeWidth = _closedStroke
        ..color = Tokens.lensVisor);
}

/// All good: each eye a happy arc, like a smile turned into eyes (^ ^).
void _happy(Canvas canvas, Offset c) {
  final path = Path()
    ..moveTo(c.dx - _happyHalfWidth, c.dy + 3)
    ..quadraticBezierTo(c.dx, c.dy + 3 - _happyRise, c.dx + _happyHalfWidth, c.dy + 3);
  canvas.drawPath(
      path,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeCap = StrokeCap.round
        ..strokeWidth = _closedStroke + 0.6
        ..color = Tokens.lensVisor);
}
