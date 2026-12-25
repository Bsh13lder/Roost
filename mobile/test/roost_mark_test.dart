import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/theme/tokens.dart';
import 'package:roost_mobile/widgets/roost_mark.dart';

(int, int) pngSize(Uint8List png) {
  final b = ByteData.sublistView(png);
  return (b.getUint32(16), b.getUint32(20));
}

// Logo B (owner, 2026-11-14): the bot's own computer, its screen the face, two lens eyes and a stand.
void main() {
  test('the mark is drawn on a 96-unit grid: a screen, two capsule eyes (no pupils), a stand', () {
    expect(roostMarkScreen, const Rect.fromLTWH(10, 16, 76, 56));
    expect(roostMarkEyes.map((e) => e.center).toList(), const [Offset(36, 44), Offset(60, 44)]);
    expect(roostMarkEyes.every((e) => e.height > 2 * e.width), isTrue);
    expect(roostMarkEyeEnd, roostMarkEyes.first.width / 2);
    expect(roostMarkStand, const Rect.fromLTWH(38, 76, 20, 5));
  });

  test('its colours are the brand tokens: the light screen, dark eyes, amber stand', () {
    // Version 2 of the checkup's sketches (owner, 2026-11-14).
    expect(roostMarkColours.screen, const Color(0xFFE7E9F2));
    expect(roostMarkColours.eye, const Color(0xFF12141C));
    expect(roostMarkColours.stand, const Color(0xFFF0A24A));
  });

  testWidgets('roostMarkPng draws a square PNG of the asked size', (tester) async {
    await tester.runAsync(() async {
      final png = await roostMarkPng(size: 96, background: Tokens.bg, corner: 0.22);
      expect(pngSize(png), (96, 96));
    });
  });

  testWidgets('RoostMark paints and reads as Roost', (tester) async {
    await tester.pumpWidget(const MaterialApp(home: Center(child: RoostMark(size: 48))));
    expect(find.bySemanticsLabel('Roost'), findsOneWidget);
    expect(tester.getSize(find.byType(RoostMark)), const Size(48, 48));
  });
}
