import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'lensbot.dart';
import 'screenbot_geometry.dart';

/// The box a bot's screenbot (screen, stand or legs, antenna) covers on the 96-unit grid.
ui.Rect lensbotBounds(String shape) => screenGeometry(screenOf(shape)).bounds;

/// Draws a bot's screenbot exactly as the app does (no shadow, no star) into a
/// [size]×[size] PNG: centred, its longer side [fill] of the image, on an
/// optional [background] with corners of [corner]×size. Used for the app's
/// launcher icon (tool) and each bot's face on its notifications.
Future<Uint8List> lensbotPng({
  required ui.Color colour,
  required String shape,
  required int size,
  ui.Color? background,
  double fill = 0.9,
  double corner = 0,
}) async {
  final recorder = ui.PictureRecorder();
  final canvas = ui.Canvas(recorder);
  final side = size.toDouble();
  if (background != null) {
    final rect = ui.Rect.fromLTWH(0, 0, side, side);
    canvas.drawRRect(ui.RRect.fromRectAndRadius(rect, ui.Radius.circular(side * corner)),
        ui.Paint()..color = background);
  }
  final box = lensbotBounds(shape);
  final scale = side * fill / math.max(box.width, box.height);
  canvas.translate(side / 2, side / 2);
  canvas.scale(scale);
  canvas.translate(-box.center.dx, -box.center.dy);
  LensbotPainter(colour, shape: shape, shadow: false)
      .paint(canvas, const ui.Size(screenbotGrid, screenbotGrid));
  final image = await recorder.endRecording().toImage(size, size);
  try {
    final data = await image.toByteData(format: ui.ImageByteFormat.png);
    if (data == null) throw StateError('the PNG could not be made');
    return data.buffer.asUint8List();
  } finally {
    image.dispose();
  }
}
