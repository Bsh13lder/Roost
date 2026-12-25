import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/computer/rfb_framebuffer.dart';
import 'package:roost_mobile/computer/rfb_pictures.dart';

// Owner, 2026-11-17: "when the bot clicks, the whole screen box goes black and
// stays black until I reload; the screen also lags". A picture is built at
// most once per [pictureMinGap], never twice at once, a build that never
// answers is given up after [pictureBuildTimeout], and an image is disposed
// only once a newer one has replaced it for a while.

class _Decoder {
  final calls = <void Function(ui.Image)>[];
  void call(Uint8List rgba, int w, int h, void Function(ui.Image) done) =>
      calls.add(done);
}

void main() {
  late ui.Image base;
  late _Decoder decoder;
  late RfbPictures pictures;
  late int shown;
  final fb = RfbFramebuffer(2, 2);

  Future<void> setUpPictures(WidgetTester tester) async {
    base = (await tester.runAsync(() => createTestImage(width: 2, height: 2)))!;
    decoder = _Decoder();
    shown = 0;
    pictures = RfbPictures(decode: decoder.call, onImage: () => shown++);
  }

  testWidgets('updates within the gap are coalesced into one more build',
      (tester) async {
    await setUpPictures(tester);
    for (var i = 0; i < 10; i++) {
      pictures.request(fb);
    }
    expect(decoder.calls, hasLength(1));
    decoder.calls.single(base.clone());
    expect(shown, 1);
    pictures.request(fb);
    pictures.request(fb);
    expect(decoder.calls, hasLength(1)); // still inside the gap
    await tester.pump(pictureMinGap);
    expect(decoder.calls, hasLength(2));
    pictures.dispose();
  });

  testWidgets('never more than one build in flight', (tester) async {
    await setUpPictures(tester);
    pictures.request(fb);
    await tester.pump(pictureMinGap * 3);
    pictures.request(fb);
    await tester.pump(pictureMinGap * 3);
    expect(decoder.calls, hasLength(1));
    pictures.dispose();
  });

  testWidgets('a build that never answers is given up and tried again',
      (tester) async {
    await setUpPictures(tester);
    pictures.request(fb);
    await tester.pump(pictureBuildTimeout);
    expect(decoder.calls, hasLength(2));
    final late = base.clone();
    decoder.calls.first(late); // the stuck build answers after all
    expect(late.debugDisposed, isTrue);
    expect(pictures.image, isNull);
    final fresh = base.clone();
    decoder.calls.last(fresh);
    expect(pictures.image, same(fresh));
    pictures.dispose();
  });

  testWidgets('an image is disposed only after a newer one replaced it',
      (tester) async {
    await setUpPictures(tester);
    final images = [base.clone(), base.clone(), base.clone()];
    for (final image in images) {
      pictures.request(fb);
      decoder.calls.last(image);
      await tester.pump(pictureMinGap);
    }
    expect(pictures.image, same(images[2]));
    expect(images[1].debugDisposed, isFalse); // the painter may still hold it
    expect(images[0].debugDisposed, isTrue);
    pictures.dispose();
    expect(images[1].debugDisposed && images[2].debugDisposed, isTrue);
  });
}
