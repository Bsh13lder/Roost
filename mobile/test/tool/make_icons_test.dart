// Draws Roost's launcher and notification icons from Roost's mark, logo B (owner, 2026-11-14:
// "I like B, it's amazing"; it replaces Gela's Lensbot of 2026-10-23): the bot's own computer, its
// screen the face (lib/widgets/roost_mark.dart). Skipped in normal runs; to redraw them, from mobile/:
//
//   MAKE_ROOST_ICONS=1 flutter test test/tool/make_icons_test.dart
//
// It writes the legacy launcher PNGs (mipmap-*/ic_launcher.png), the adaptive
// icon's foreground PNGs (drawable-*/ic_launcher_foreground.png) and the
// white notification silhouette (drawable/ic_stat_roost.xml), and copies
// previews to ROOST_ICON_PREVIEW_DIR when it is set.
import 'dart:io';
import 'dart:ui';

import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/theme/tokens.dart';
import 'package:roost_mobile/widgets/roost_mark.dart';

const res = 'android/app/src/main/res';

/// The mark's widest part (the screen) as a share of its 96-unit grid.
final markWidth = roostMarkScreen.width / roostMarkGrid;

/// Legacy icons: the whole square shows; a rounded dark tile, the screen 72% of it wide.
const legacy = {'mdpi': 48, 'hdpi': 72, 'xhdpi': 96, 'xxhdpi': 144, 'xxxhdpi': 192};
final legacyFill = 0.72 / markWidth;

/// Adaptive foreground: 108 dp a side; the launcher's mask shows the middle 72
/// and the content stays inside the 66 dp safe circle.
const adaptiveDensity = {'mdpi': 1.0, 'hdpi': 1.5, 'xhdpi': 2.0, 'xxhdpi': 3.0, 'xxxhdpi': 4.0};
final adaptiveFill = (52 / 108) / markWidth;

String _n(double v) => v.toStringAsFixed(2).replaceFirst(RegExp(r'\.?0+$'), '');

String _roundRect(Rect r, double rad) =>
    'M${_n(r.left + rad)},${_n(r.top)} H${_n(r.right - rad)} '
    'A${_n(rad)},${_n(rad)} 0 0 1 ${_n(r.right)},${_n(r.top + rad)} V${_n(r.bottom - rad)} '
    'A${_n(rad)},${_n(rad)} 0 0 1 ${_n(r.right - rad)},${_n(r.bottom)} H${_n(r.left + rad)} '
    'A${_n(rad)},${_n(rad)} 0 0 1 ${_n(r.left)},${_n(r.bottom - rad)} V${_n(r.top + rad)} '
    'A${_n(rad)},${_n(rad)} 0 0 1 ${_n(r.left + rad)},${_n(r.top)} Z';

/// The mark as a white silhouette on the 48-unit grid: the screen with its two capsule eyes cut
/// out, and the stand.
String statIconXml() {
  final box = roostMarkScreen.expandToInclude(roostMarkStand);
  final s = 44 / box.width;
  Offset at(Offset p) => Offset(24 + (p.dx - box.center.dx) * s, 24 + (p.dy - box.center.dy) * s);
  Rect rect(Rect r) => Rect.fromPoints(at(r.topLeft), at(r.bottomRight));
  final screen = StringBuffer(_roundRect(rect(roostMarkScreen), roostMarkScreenRadius * s));
  for (final eye in roostMarkEyes) {
    screen.write(' ${_roundRect(rect(eye), roostMarkEyeEnd * s)}');
  }
  final stand = _roundRect(rect(roostMarkStand), roostMarkStand.height / 2 * s);
  return '''<?xml version="1.0" encoding="utf-8"?>
<!-- Roost's notification icon: the mark (logo B) as a white silhouette, the screen with its two
     capsule eyes cut out, and the stand. Android draws a notification's small icon
     from alpha alone. Drawn by test/tool/make_icons_test.dart from lib/widgets/roost_mark.dart. -->
<vector xmlns:android="http://schemas.android.com/apk/res/android"
    android:width="24dp"
    android:height="24dp"
    android:viewportWidth="48"
    android:viewportHeight="48">
    <path
        android:fillColor="#FFFFFFFF"
        android:fillType="evenOdd"
        android:pathData="$screen" />
    <path
        android:fillColor="#FFFFFFFF"
        android:pathData="$stand" />
</vector>
''';
}

Future<void> _write(String path, List<int> bytes, String? preview) async {
  File(path)
    ..parent.createSync(recursive: true)
    ..writeAsBytesSync(bytes);
  if (preview != null) {
    File('$preview/${path.split('/res/').last.replaceAll('/', '_')}')
      ..parent.createSync(recursive: true)
      ..writeAsBytesSync(bytes);
  }
}

void main() {
  final on = Platform.environment['MAKE_ROOST_ICONS'] == '1';
  final preview = Platform.environment['ROOST_ICON_PREVIEW_DIR'];

  testWidgets('draw the launcher and notification icons', (tester) async {
    await tester.runAsync(() async {
      for (final MapEntry(key: dpi, value: px) in legacy.entries) {
        final png = await roostMarkPng(size: px, background: Tokens.bg, fill: legacyFill, corner: 0.22);
        await _write('$res/mipmap-$dpi/ic_launcher.png', png, preview);
      }
      for (final MapEntry(key: dpi, value: d) in adaptiveDensity.entries) {
        final png = await roostMarkPng(size: (108 * d).round(), fill: adaptiveFill);
        await _write('$res/drawable-$dpi/ic_launcher_foreground.png', png, preview);
      }
      final big = await roostMarkPng(size: 512, background: Tokens.bg, fill: legacyFill, corner: 0.22);
      if (preview != null) await _write('$preview/logo-512.png', big, null);
    });
    final xml = statIconXml();
    File('$res/drawable/ic_stat_roost.xml').writeAsStringSync(xml);
    if (preview != null) File('$preview/ic_stat_roost.xml').writeAsStringSync(xml);
  }, skip: !on);
}
