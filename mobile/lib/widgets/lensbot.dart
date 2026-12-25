import 'dart:ui' as ui;

import 'package:flutter/material.dart';

import '../api/models.dart';
import '../theme/tokens.dart';
import 'lens_doing.dart';
import 'lens_eyes.dart';
import 'screenbot_badges.dart';
import 'screenbot_geometry.dart';
import 'screenbot_mood.dart';

export 'screenbot_motion.dart' show LensbotAvatar;

/// The pose's bob and nod are on the old 48-unit grid; the screenbot's is 96.
const _poseScale = screenbotGrid / 48;
const _lightLuminance = 0.6;
const _standTint = 0.4; // the stand: the bot's colour lightened, as on the web
const _outlineWidth = 1.2;
const _shadowRect = Rect.fromLTWH(22, 82, 52, 5);

/// A bot drawn as a screenbot (docs/plans/2026-11-14-roost-screenbots.md): a rounded screen in the
/// bot's colour (its shape picks one of six screens), two lens eyes, a stand, the status as an
/// emotion with its badge, and the main bot's star. On the mark's 96-unit grid.
class LensbotPainter extends CustomPainter {
  LensbotPainter(this.colour,
      {this.shape = 'mochi',
      this.star = false,
      this.status = BotStatus.resting,
      this.activity,
      this.shadow = true,
      this.pose,
      this.motion = MoodMotion.still,
      this.happy = false,
      this.picture});

  final Color colour;
  final String shape;
  final bool star;
  final BotStatus status;

  /// The bot's status line: a Stuck bot whose line says it waits for a sign-in shows the calm wait.
  final String? activity;

  /// The soft ground shadow; an icon leaves it out.
  final bool shadow;

  /// A working robot's moment (lens_doing.dart): its pupils look where the work is, it bobs, tilts
  /// and nods. Null: the mood's own look.
  final LensPose? pose;

  /// The mood's motion at this moment; [MoodMotion.still] with reduced motion (every mark stays).
  final MoodMotion motion;

  /// All good: a run just finished, and the eyes are happy arcs for a moment.
  final bool happy;

  /// The bot's own picture: it fills the screen and the eyes hide.
  final ui.Image? picture;

  BotMood get mood => moodOf(status, activity: activity);

  @override
  void paint(Canvas canvas, Size size) {
    final g = screenGeometry(screenOf(shape));
    final look = moodLook(mood);
    canvas.save();
    canvas.scale(size.width / screenbotGrid);
    if (look.opacity < 1) {
      canvas.saveLayer(null, Paint()..color = Color.fromRGBO(0, 0, 0, look.opacity));
    }
    if (shadow) canvas.drawOval(_shadowRect, Paint()..color = Tokens.lensShadow);
    _move(canvas, g);
    _behind(canvas, g);
    _screen(canvas, g, look);
    paintBadge(canvas, g, look, motion, small: size.width < screenbotSmallPx);
    if (star) paintStar(canvas, starCentre(g, badgeOnCorner: look.onCorner));
    if (look.opacity < 1) canvas.restore();
    canvas.restore();
  }

  void _move(Canvas canvas, ScreenGeometry g) {
    final p = pose ?? const LensPose();
    canvas.translate(motion.dx, (p.bob + p.nod) * _poseScale + motion.dy);
    final foot = Offset(g.screen.center.dx, g.bounds.bottom);
    canvas.translate(foot.dx, foot.dy);
    canvas.scale(motion.scale);
    canvas.translate(-foot.dx, -foot.dy);
    final c = g.screen.center;
    canvas.translate(c.dx, c.dy);
    canvas.rotate(p.tilt + motion.tilt);
    canvas.translate(-c.dx, -c.dy);
  }

  bool get _light => colour.computeLuminance() > _lightLuminance;

  Color get _standColour => _light ? Tokens.lensInk : Color.lerp(colour, Tokens.lensSclera, _standTint)!;

  void _behind(Canvas canvas, ScreenGeometry g) {
    final paint = Paint()
      ..isAntiAlias = true
      ..color = _standColour;
    final stand = g.stand;
    if (stand != null) {
      canvas.drawRRect(RRect.fromRectAndRadius(stand, Radius.circular(stand.height / 2)), paint);
    }
    for (final leg in g.legs) {
      canvas.drawRRect(RRect.fromRectAndRadius(leg, Radius.circular(leg.width / 2)), paint);
    }
    final a = g.antenna;
    if (a != null) {
      canvas.drawLine(a.from, a.to, Paint()
        ..color = _standColour
        ..strokeWidth = 3
        ..strokeCap = StrokeCap.round);
      canvas.drawCircle(a.ball, a.ballRadius, paint);
    }
  }

  void _screen(Canvas canvas, ScreenGeometry g, MoodLook look) {
    final rr = g.screenRRect;
    canvas.drawRRect(rr, Paint()..color = colour);
    final image = picture;
    if (image != null) {
      _picture(canvas, rr, image);
    } else {
      final eyes = (pose?.pupil ?? Offset.zero) + look.pupil + motion.pupil;
      paintEyes(canvas, g, look, colour, look: eyes, blink: motion.blink, happy: happy);
    }
    if (_light) {
      canvas.drawRRect(
          rr,
          Paint()
            ..style = PaintingStyle.stroke
            ..strokeWidth = _outlineWidth
            ..color = Tokens.avatarOutline);
    }
  }

  void _picture(Canvas canvas, RRect rr, ui.Image image) {
    final src = _cover(Size(image.width.toDouble(), image.height.toDouble()), rr.outerRect.size);
    canvas.save();
    canvas.clipRRect(rr);
    canvas.drawImageRect(image, src, rr.outerRect, Paint()..filterQuality = FilterQuality.medium);
    canvas.restore();
  }

  @override
  bool shouldRepaint(LensbotPainter old) =>
      old.colour != colour ||
      old.shape != shape ||
      old.star != star ||
      old.status != status ||
      old.activity != activity ||
      old.shadow != shadow ||
      old.pose != pose ||
      old.motion != motion ||
      old.happy != happy ||
      old.picture != picture;
}

/// The part of an image of [image] size that covers a box of [box] size (centred, like BoxFit.cover).
Rect _cover(Size image, Size box) {
  final fitted = applyBoxFit(BoxFit.cover, image, box);
  return Alignment.center.inscribe(fitted.source, Offset.zero & image);
}
