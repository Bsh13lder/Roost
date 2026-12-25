// Draws a preview sheet of the screenbots: the six screens (rows) in each status and the sign-in
// wait (columns), large and at 24 px, on the app's background. Skipped in normal runs; from mobile/:
//
//   ROOST_SCREENBOTS_PREVIEW=/path/to/preview.png flutter test test/tool/screenbots_preview_test.dart
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/models.dart';
import 'package:roost_mobile/theme/tokens.dart';
import 'package:roost_mobile/widgets/lens_specs.dart';
import 'package:roost_mobile/widgets/lensbot.dart';
import 'package:roost_mobile/widgets/screenbot_geometry.dart';

const _cell = 120.0;
const _small = 24.0;
const _pad = 12.0;

/// One shape per screen, a colour each.
final _rows = [
  for (final (i, kind) in ScreenKind.values.indexed)
    (
      screenOfShape.entries.firstWhere((e) => e.value == kind).key,
      Avatar(color: robotColours[i * 2 % robotColours.length].$1).colour,
    ),
];

final _columns = <(BotStatus, String?)>[
  (BotStatus.resting, null),
  (BotStatus.onIt, null),
  (BotStatus.askingYou, null),
  (BotStatus.stuck, null),
  (BotStatus.offDuty, null),
  (BotStatus.stuck, 'Waiting for you to sign in to example.com.'),
];

void main() {
  final out = Platform.environment['ROOST_SCREENBOTS_PREVIEW'];
  testWidgets('draws the screenbots preview sheet', (tester) async {
    await tester.runAsync(() async {
      final width = (_columns.length * (_cell + _small + _pad) + _pad);
      final height = (_rows.length * (_cell + _pad) + _pad);
      final recorder = ui.PictureRecorder();
      final canvas = Canvas(recorder);
      canvas.drawRect(Rect.fromLTWH(0, 0, width, height), Paint()..color = Tokens.bg);
      for (final (r, (shape, colour)) in _rows.indexed) {
        for (final (c, (status, activity)) in _columns.indexed) {
          final x = _pad + c * (_cell + _small + _pad), y = _pad + r * (_cell + _pad);
          for (final (side, dy) in [(_cell, 0.0), (_small, _cell - _small)]) {
            canvas.save();
            canvas.translate(x + (side == _cell ? 0 : _cell), y + dy);
            LensbotPainter(colour, shape: shape, status: status, activity: activity, star: r == 0)
                .paint(canvas, Size.square(side));
            canvas.restore();
          }
        }
      }
      final image = await recorder.endRecording().toImage(width.round(), height.round());
      final png = await image.toByteData(format: ui.ImageByteFormat.png);
      image.dispose();
      File(out!).writeAsBytesSync(png!.buffer.asUint8List());
    });
  }, skip: out == null || out.isEmpty);
}
