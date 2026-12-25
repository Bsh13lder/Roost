// Roost's mark, logo B (owner, 2026-11-14): a bot's own computer whose screen is its face, two solid
// dark capsule eyes on the screen (Grok-style, like every bot's; owner 2026-11-15) and a stand under it. The web draws the same shapes (web/src/components/brand/
// RoostMark.tsx); the launcher and notification icons are drawn from these by
// test/tool/make_icons_test.dart.
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/widgets.dart';

import '../theme/tokens.dart';

/// The grid every shape below is drawn on.
const roostMarkGrid = 96.0;
const roostMarkScreen = Rect.fromLTWH(10, 16, 76, 56);
const roostMarkScreenRadius = 14.0;
const roostMarkStand = Rect.fromLTWH(38, 76, 20, 5);
/// The eye size every bot's eyes are scaled from (screenbot_geometry.dart).
const roostMarkEyeRadius = 11.0;

/// The mark's two capsule eyes, and their round ends' radius.
const roostMarkEyes = <Rect>[Rect.fromLTWH(30.5, 32, 11, 24), Rect.fromLTWH(54.5, 32, 11, 24)];
const roostMarkEyeEnd = 5.5;

typedef RoostMarkColours = ({Color screen, Color eye, Color stand});

const roostMarkColours = (
  screen: Tokens.brandScreen,
  eye: Tokens.brandEye,
  stand: Tokens.brandStand,
);

/// Paints the mark into a [size] box, scaled from the 96-unit grid.
class RoostMarkPainter extends CustomPainter {
  const RoostMarkPainter();

  @override
  void paint(Canvas canvas, Size size) {
    canvas.save();
    canvas.scale(size.width / roostMarkGrid, size.height / roostMarkGrid);
    final paint = Paint()..isAntiAlias = true;
    canvas.drawRRect(
      RRect.fromRectAndRadius(roostMarkScreen, const Radius.circular(roostMarkScreenRadius)),
      paint..color = roostMarkColours.screen,
    );
    for (final eye in roostMarkEyes) {
      canvas.drawRRect(RRect.fromRectAndRadius(eye, const Radius.circular(roostMarkEyeEnd)),
          paint..color = roostMarkColours.eye);
    }
    canvas.drawRRect(
      RRect.fromRectAndRadius(roostMarkStand, Radius.circular(roostMarkStand.height / 2)),
      paint..color = roostMarkColours.stand,
    );
    canvas.restore();
  }

  @override
  bool shouldRepaint(RoostMarkPainter oldDelegate) => false;
}

/// The mark as a widget, read as "Roost".
class RoostMark extends StatelessWidget {
  const RoostMark({super.key, this.size = 32});

  final double size;

  @override
  Widget build(BuildContext context) => Semantics(
        label: 'Roost',
        image: true,
        child: CustomPaint(size: Size.square(size), painter: const RoostMarkPainter()),
      );
}

/// The mark in a [size]×[size] PNG: its 96-unit grid scaled to [fill] of the image, on an optional
/// [background] with corners of [corner]×size. Used for the launcher icons.
Future<Uint8List> roostMarkPng({
  required int size,
  Color? background,
  double fill = 1,
  double corner = 0,
}) async {
  final recorder = ui.PictureRecorder();
  final canvas = Canvas(recorder);
  final side = size.toDouble();
  if (background != null) {
    canvas.drawRRect(
      RRect.fromRectAndRadius(Rect.fromLTWH(0, 0, side, side), Radius.circular(side * corner)),
      Paint()..color = background,
    );
  }
  final drawn = side * fill;
  canvas.translate((side - drawn) / 2, (side - drawn) / 2);
  const RoostMarkPainter().paint(canvas, Size.square(drawn));
  final image = await recorder.endRecording().toImage(size, size);
  try {
    final data = await image.toByteData(format: ui.ImageByteFormat.png);
    if (data == null) throw StateError('the PNG could not be made');
    return data.buffer.asUint8List();
  } finally {
    image.dispose();
  }
}
