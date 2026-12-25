import 'dart:async';
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'rfb_framebuffer.dart';

/// At most one picture build per this gap (about 15 a second): a full
/// 1280×800 build on every screen update made the phone's screen lag.
const pictureMinGap = Duration(milliseconds: 66);

/// A build that has not answered by then is given up and tried again. On some
/// Android phones the engine's decode never answers, which froze the screen.
const pictureBuildTimeout = Duration(seconds: 3);

/// Turns RGBA bytes into an image; [done] gets it. The bytes are copied at
/// the call, so the framebuffer may change right after.
typedef PixelDecoder = void Function(
    Uint8List rgba, int width, int height, void Function(ui.Image) done);

void decodePixels(Uint8List rgba, int width, int height,
        void Function(ui.Image) done) =>
    ui.decodeImageFromPixels(
        rgba, width, height, ui.PixelFormat.rgba8888, done);

/// The pictures of one live screen: builds are throttled, never two at once,
/// watched for a build that never answers, and an image is disposed only
/// after a newer one has replaced it for a whole gap, so a painter that still
/// holds it never paints a disposed image.
class RfbPictures {
  RfbPictures({required this.decode, required this.onImage});

  final PixelDecoder decode;
  final void Function() onImage;

  ui.Image? _image;
  ui.Image? _retired;
  RfbFramebuffer? _fb;
  bool _dirty = false;
  bool _building = false;
  bool _disposed = false;
  int _generation = 0;
  Timer? _gap;
  Timer? _watchdog;

  /// The newest picture, or null before the first one.
  ui.Image? get image => _image;

  /// The framebuffer changed: build a picture of it soon.
  void request(RfbFramebuffer fb) {
    _fb = fb;
    _dirty = true;
    _pump();
  }

  void _pump() {
    final fb = _fb;
    if (_disposed || fb == null || !_dirty || _building) return;
    if (_gap?.isActive ?? false) return;
    _dirty = false;
    _building = true;
    final generation = ++_generation;
    _gap = Timer(pictureMinGap, _pump);
    _watchdog?.cancel();
    _watchdog = Timer(pictureBuildTimeout, () => _giveUp(generation));
    decode(fb.rgba, fb.width, fb.height, (next) => _done(generation, next));
  }

  void _done(int generation, ui.Image next) {
    if (_disposed || generation != _generation || !_building) {
      next.dispose(); // a build given up on, or after dispose
      return;
    }
    _watchdog?.cancel();
    _building = false;
    _retired?.dispose();
    _retired = _image;
    _image = next;
    onImage();
    _pump();
  }

  void _giveUp(int generation) {
    if (_disposed || generation != _generation || !_building) return;
    _generation++; // its late answer is dropped
    _building = false;
    _dirty = true;
    _pump();
  }

  void dispose() {
    if (_disposed) return;
    _disposed = true;
    _gap?.cancel();
    _watchdog?.cancel();
    _retired?.dispose();
    _image?.dispose();
    _retired = null;
    _image = null;
  }
}
