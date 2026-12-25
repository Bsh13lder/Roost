import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/models.dart';
import 'package:roost_mobile/widgets/lensbot.dart';
import 'package:roost_mobile/widgets/screenbot_picture.dart';

LensbotPainter painterOf(WidgetTester tester) => tester
    .widget<CustomPaint>(find.descendant(of: find.byType(LensbotAvatar), matching: find.byType(CustomPaint)))
    .painter! as LensbotPainter;

void main() {
  test('only the gateway\'s bot picture route is fetched', () {
    expect(isAvatarPicturePath('/api/bots/b1/picture?v=abc123'), isTrue);
    expect(isAvatarPicturePath('/api/bots/b-1_2/picture'), isTrue);
    expect(isAvatarPicturePath(null), isFalse);
    expect(isAvatarPicturePath('https://evil.example/x.png'), isFalse);
    expect(isAvatarPicturePath('/api/bots/../auth/me'), isFalse);
    expect(isAvatarPicturePath('/api/media/m1'), isFalse);
  });

  testWidgets('an avatar with a picture paints it on its screen', (tester) async {
    final image = await tester.runAsync(() {
      final r = ui.PictureRecorder();
      Canvas(r).drawRect(const Rect.fromLTWH(0, 0, 4, 4), Paint()..color = const Color(0xFFEC4899));
      return r.endRecording().toImage(4, 4);
    });
    const path = '/api/bots/b1/picture?v=1';
    await tester.pumpWidget(ProviderScope(
      overrides: [avatarPictureProvider(path).overrideWith((ref) async => image!)],
      child: const MaterialApp(
        home: Center(child: LensbotAvatar(avatar: Avatar(picture: path), size: 48)),
      ),
    ));
    await tester.pump();
    expect(painterOf(tester).picture, same(image));
  });

  testWidgets('an avatar with no picture (or a strange one) needs no fetch', (tester) async {
    await tester.pumpWidget(const MaterialApp(
      home: Center(child: LensbotAvatar(avatar: Avatar(picture: 'https://evil.example/x.png'))),
    ));
    expect(painterOf(tester).picture, isNull);
  });
}
