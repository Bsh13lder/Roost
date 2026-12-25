// Screenbots (docs/plans/2026-11-14-roost-screenbots.md): every bot is a screen in its own colour
// with two lens eyes and a stand, six screens for the eighteen shapes, and the statuses as emotions.
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/models.dart';
import 'package:roost_mobile/theme/tokens.dart';
import 'package:roost_mobile/widgets/lens_specs.dart';
import 'package:roost_mobile/widgets/lensbot.dart';
import 'package:roost_mobile/widgets/lensbot_png.dart';
import 'package:roost_mobile/widgets/roost_mark.dart';
import 'package:roost_mobile/widgets/screenbot_geometry.dart';
import 'package:roost_mobile/widgets/screenbot_mood.dart';

const violet = Color(0xFF8B5CF6);
const teal = Color(0xFF14B8A6);

/// The painter's pixels at [px]×[px], read back as RGBA.
Future<(ByteData, int)> paintPixels(LensbotPainter painter, int px) async {
  final recorder = ui.PictureRecorder();
  painter.paint(Canvas(recorder), Size.square(px.toDouble()));
  final image = await recorder.endRecording().toImage(px, px);
  final data = await image.toByteData(format: ui.ImageByteFormat.rawStraightRgba);
  image.dispose();
  return (data!, px);
}

/// The colour at a point of the 96-unit grid.
Color pixelAt((ByteData, int) shot, Offset grid) {
  final (data, px) = shot;
  final x = (grid.dx * px / screenbotGrid).floor().clamp(0, px - 1);
  final y = (grid.dy * px / screenbotGrid).floor().clamp(0, px - 1);
  final i = (y * px + x) * 4;
  return Color.fromARGB(data.getUint8(i + 3), data.getUint8(i), data.getUint8(i + 1), data.getUint8(i + 2));
}

bool near(Color a, Color b, {int tolerance = 6}) =>
    ((a.r - b.r) * 255).abs() <= tolerance &&
    ((a.g - b.g) * 255).abs() <= tolerance &&
    ((a.b - b.b) * 255).abs() <= tolerance;

Matcher closeColour(Color expected) =>
    predicate<Color>((c) => near(c, expected), 'close to $expected');

Future<ui.Image> solidImage(Color colour) async {
  final recorder = ui.PictureRecorder();
  Canvas(recorder).drawRect(const Rect.fromLTWH(0, 0, 8, 8), Paint()..color = colour);
  return recorder.endRecording().toImage(8, 8);
}

void main() {
  group('six screens for the eighteen shapes', () {
    test('the table: three shapes per screen', () {
      const table = {
        ScreenKind.monitor: ['mochi', 'loaf', 'gumdrop'],
        ScreenKind.square: ['pebble', 'bun', 'acorn'],
        ScreenKind.wide: ['marsh', 'dumpling', 'muffs'],
        ScreenKind.tall: ['squish', 'cub', 'sprout'],
        ScreenKind.tv: ['cheeky', 'tower', 'helmet'],
        ScreenKind.antenna: ['bell', 'puck', 'pod'],
      };
      for (final MapEntry(key: kind, value: shapes) in table.entries) {
        for (final s in shapes) {
          expect(screenOf(s), kind, reason: s);
        }
      }
      expect(lensbotShapes, hasLength(18));
      for (final s in lensbotShapes) {
        expect(screenOfShape.containsKey(s), isTrue, reason: s);
      }
    });

    test('legacy shapes keep their Lensbot and its screen; an unknown one is the monitor', () {
      for (final MapEntry(key: old, value: lens) in legacyShapeToLensbot.entries) {
        expect(screenOf(old), screenOfShape[lens], reason: old);
      }
      expect(screenOf('dome'), ScreenKind.monitor); // dome → mochi
      expect(screenOf('cape'), ScreenKind.tv); // cape → helmet
      expect(screenOf('something new'), ScreenKind.monitor);
      expect(screenOf(''), ScreenKind.monitor);
    });

    test('each screen has the spec\'s size and corner on the mark\'s grid', () {
      expect(screenbotGrid, roostMarkGrid);
      (double, double, double) of(ScreenKind k) {
        final g = screenGeometry(k);
        return (g.screen.width, g.screen.height, g.radius);
      }

      expect(of(ScreenKind.monitor), (76, 56, 14));
      expect(of(ScreenKind.square), (62, 58, 16));
      expect(of(ScreenKind.wide), (84, 48, 12));
      expect(of(ScreenKind.tall), (52, 66, 14));
      expect(of(ScreenKind.tv), (72, 54, 22));
      expect(of(ScreenKind.antenna), (76, 56, 14));
      expect(screenGeometry(ScreenKind.monitor).screen, roostMarkScreen);
      expect(screenGeometry(ScreenKind.monitor).stand, roostMarkStand);
    });

    test('the tv stands on two short legs; the antenna screen has an antenna and a ball', () {
      final tv = screenGeometry(ScreenKind.tv);
      expect(tv.legs, hasLength(2));
      expect(tv.stand, isNull);
      expect(screenGeometry(ScreenKind.monitor).antenna, isNull);
      final antenna = screenGeometry(ScreenKind.antenna);
      expect(antenna.antenna, isNotNull);
      expect(antenna.antenna!.ball.dy, lessThan(antenna.screen.top));
      expect(antenna.stand, isNotNull);
    });

    test('two eyes of radius 11 with pupils of 6 (bigger than the mark), centred on every screen', () {
      expect(screenbotEyeRadius, roostMarkEyeRadius);
      expect(screenbotPupilRadius, 6.0);
      for (final k in ScreenKind.values) {
        final g = screenGeometry(k);
        expect(g.eyes, hasLength(2));
        for (final e in g.eyes) {
          expect(e.dy, g.screen.center.dy, reason: '$k');
          final eye = Rect.fromCircle(center: e, radius: screenbotEyeRadius);
          expect(g.screen.contains(eye.topLeft) && g.screen.contains(eye.bottomRight), isTrue,
              reason: '$k');
        }
      }
    });
  });

  group('the five emotions and the sign-in wait', () {
    test('a Stuck bot waiting for a sign-in has its own mood', () {
      expect(moodOf(BotStatus.resting), BotMood.resting);
      expect(moodOf(BotStatus.onIt), BotMood.onIt);
      expect(moodOf(BotStatus.askingYou), BotMood.asking);
      expect(moodOf(BotStatus.stuck), BotMood.stuck);
      expect(moodOf(BotStatus.offDuty), BotMood.offDuty);
      expect(moodOf(BotStatus.stuck, activity: 'Waiting for you to sign in to x.com.'), BotMood.signIn);
      expect(moodOf(BotStatus.stuck, activity: 'Stuck on x.com: a code check.'), BotMood.stuck);
      expect(moodOf(BotStatus.resting, activity: 'Waiting for you to sign in'), BotMood.resting);
    });

    test('each mood has its own badge colour; the sign-in wait is the calm info blue', () {
      expect(moodLook(BotMood.resting).badge, isNull);
      expect(moodLook(BotMood.onIt).badge, Tokens.statusOnIt);
      expect(moodLook(BotMood.asking).badge, Tokens.statusAsking);
      expect(moodLook(BotMood.stuck).badge, Tokens.statusStuck);
      expect(moodLook(BotMood.signIn).badge, Tokens.statusSignIn);
      expect(Tokens.statusSignIn, Tokens.info);
      expect(Tokens.statusSignIn, isNot(Tokens.statusStuck));
      expect(Tokens.statusStuck, Tokens.danger);
      expect(Tokens.statusAsking, Tokens.warn);
    });

    test('the eyes and lids say the mood without motion', () {
      final rest = moodLook(BotMood.resting);
      expect(rest.lids, [(0.0, 0.0), (0.0, 0.0)]); // awake and friendly, never heavy-lidded
      expect(moodLook(BotMood.onIt).lids, [(0.0, 0.0), (0.0, 0.0)]);
      final ask = moodLook(BotMood.asking);
      expect(ask.lids, [(0.0, 0.0), (0.0, 0.0)]);
      expect(ask.pupil.dy, lessThan(0)); // up toward you
      expect(ask.glyph, BadgeGlyph.question);
      final stuck = moodLook(BotMood.stuck);
      expect(stuck.tilt, greaterThan(0)); // the eyes droop outward
      expect(stuck.stretch.$2, lessThan(1));
      expect(moodLook(BotMood.onIt).stretch.$2, lessThan(1)); // On it narrows the eyes
      expect(ask.stretch.$2, greaterThan(1)); // Asking you widens them
      expect(stuck.glyph, BadgeGlyph.bang);
      final off = moodLook(BotMood.offDuty);
      expect(off.closed, isTrue);
      expect(off.opacity, closeTo(0.55, 0.001));
      expect(off.glyph, BadgeGlyph.zs);
      final signIn = moodLook(BotMood.signIn);
      expect(signIn.lids, ask.lids);
      expect(signIn.pupil, ask.pupil);
      expect(signIn.glyph, BadgeGlyph.question);
      for (final m in BotMood.values) {
        if (m != BotMood.offDuty) expect(moodLook(m).opacity, 1, reason: '$m');
      }
    });

    test('motion: each mood has its own loop, and none at all when still', () {
      List<MoodMotion> loop(BotMood m) => [for (var s = 0.0; s < moodCycleSeconds; s += 0.05) moodMotion(m, s)];
      expect(moodMotion(BotMood.resting, 0.9).scale, greaterThan(1.0));
      expect(moodMotion(BotMood.resting, 0.9).scale, lessThanOrEqualTo(1.031));
      expect(loop(BotMood.resting).any((m) => m.pupil.dx != 0), isTrue); // looks around
      expect(loop(BotMood.resting).any((m) => m.blink > 0.5), isTrue); // blinks
      expect(loop(BotMood.onIt).map((m) => m.pupil.dx).toSet().length, greaterThan(2)); // reads along
      expect(loop(BotMood.onIt).any((m) => m.tilt < 0), isTrue); // stops to think
      expect(moodMotion(BotMood.onIt, 0).spark, isNot(moodMotion(BotMood.onIt, 0.3).spark));
      expect(loop(BotMood.asking).any((m) => m.dy > 0), isTrue); // nods
      expect(loop(BotMood.asking).any((m) => m.tilt > 0.1) && loop(BotMood.asking).any((m) => m.tilt < -0.1),
          isTrue); // tilts its head both ways, curious
      expect(loop(BotMood.stuck).any((m) => m.dx.abs() > 1), isTrue); // shakes its head
      expect(loop(BotMood.stuck).any((m) => m.dy > 1), isTrue); // slumps
      expect(loop(BotMood.offDuty).every((m) => m.blink == 0 && m.dx == 0), isTrue); // sleeps, breathing
      expect(loop(BotMood.offDuty).any((m) => m.scale > 1.01), isTrue);
      expect(moodMotion(BotMood.resting, moodCycleSeconds - 1e-9), isNotNull);
      expect(MoodMotion.still.scale, 1);
      expect(MoodMotion.still.dy, 0);
      expect(MoodMotion.still.blink, 0);
    });
  });

  group('painting', () {
    final monitor = screenGeometry(ScreenKind.monitor);
    final between = Offset(48, monitor.screen.bottom - 6); // screen, below the eyes
    final badge = badgeCentre(monitor);

    testWidgets('the screen is the bot\'s colour, the eyes dark, the stand not the brand amber',
        (tester) async {
      await tester.runAsync(() async {
        final shot = await paintPixels(LensbotPainter(violet, shape: 'mochi', shadow: false), 96);
        expect(pixelAt(shot, between), closeColour(violet));
        final eye = monitor.eyes[0];
        expect(pixelAt(shot, eye + const Offset(0, 8.5)), closeColour(Tokens.lensVisor));
        final stand = pixelAt(shot, monitor.stand!.center);
        expect(near(stand, Tokens.brandStand), isFalse);
        expect(near(stand, violet), isFalse);
      });
    });

    testWidgets('a light colour gets a dark stand', (tester) async {
      await tester.runAsync(() async {
        final shot = await paintPixels(
            LensbotPainter(const Color(0xFFFFFFFF), shape: 'mochi', shadow: false), 96);
        expect(pixelAt(shot, monitor.stand!.center), closeColour(Tokens.lensInk));
      });
    });

    testWidgets('Resting has no badge; Stuck a red dot; the sign-in wait a blue one', (tester) async {
      await tester.runAsync(() async {
        Future<Color> at(BotStatus s, {String? activity}) async => pixelAt(
            await paintPixels(
                LensbotPainter(teal, status: s, activity: activity, shadow: false), 96),
            badge + const Offset(-6, 0));
        expect(near(await at(BotStatus.resting), Tokens.statusStuck), isFalse);
        expect(near(await at(BotStatus.resting), Tokens.statusSignIn), isFalse);
        expect(await at(BotStatus.stuck), closeColour(Tokens.statusStuck));
        expect(await at(BotStatus.askingYou), closeColour(Tokens.statusAsking));
        final signIn = await at(BotStatus.stuck, activity: 'Waiting for you to sign in to x.com.');
        expect(signIn, closeColour(Tokens.statusSignIn));
        expect(near(signIn, Tokens.statusStuck), isFalse);
      });
    });

    testWidgets('below 32 px the badge stays as a solid dot', (tester) async {
      await tester.runAsync(() async {
        final shot = await paintPixels(
            LensbotPainter(teal, status: BotStatus.stuck, shadow: false), 24);
        expect(pixelAt(shot, badge), closeColour(Tokens.statusStuck));
        final ask = await paintPixels(
            LensbotPainter(teal, status: BotStatus.askingYou, shadow: false), 24);
        expect(pixelAt(ask, badge), closeColour(Tokens.statusAsking));
      });
    });

    testWidgets('Off duty: closed eyes and the whole bot faded', (tester) async {
      await tester.runAsync(() async {
        final shot = await paintPixels(
            LensbotPainter(violet, status: BotStatus.offDuty, shadow: false), 96);
        final screen = pixelAt(shot, between);
        expect(screen.a, closeTo(0.55, 0.03));
        // The eye's lower half is screen colour now, not the dark lens.
        final eyeLow = pixelAt(shot, monitor.eyes[0] + const Offset(0, 8.5));
        expect(near(eyeLow.withValues(alpha: 1), Tokens.lensVisor, tolerance: 30), isFalse);
      });
    });

    testWidgets('the eyes are solid dark capsules with no light pupil, in every mood', (tester) async {
      await tester.runAsync(() async {
        final g = monitor;
        for (final s in [BotStatus.resting, BotStatus.onIt, BotStatus.askingYou, BotStatus.stuck]) {
          final look = moodLook(moodOf(s));
          final shot = await paintPixels(LensbotPainter(teal, status: s, shadow: false), 96);
          expect(pixelAt(shot, g.eyes[1] + look.pupil * pupilReach), closeColour(Tokens.lensVisor), reason: '$s');
        }
      });
    });

    testWidgets('All good: happy arcs replace the eyes, dark above the middle, the screen below', (tester) async {
      await tester.runAsync(() async {
        final shot = await paintPixels(LensbotPainter(teal, happy: true, shadow: false), 96);
        final eye = monitor.eyes[0];
        expect(pixelAt(shot, eye + const Offset(0, 6)), closeColour(teal)); // the capsule is gone
        expect(pixelAt(shot, eye + const Offset(0, -1.5)), closeColour(Tokens.lensVisor)); // the arc's top
      });
    });

    testWidgets('a picture fills the screen, the eyes hide, the stand stays', (tester) async {
      await tester.runAsync(() async {
        const pink = Color(0xFFEC4899);
        final picture = await solidImage(pink);
        final shot = await paintPixels(
            LensbotPainter(violet, shape: 'mochi', picture: picture, shadow: false), 96);
        expect(pixelAt(shot, between), closeColour(pink));
        expect(pixelAt(shot, monitor.eyes[0]), closeColour(pink));
        expect(pixelAt(shot, monitor.eyes[1] + const Offset(0, 8.5)), closeColour(pink));
        expect(near(pixelAt(shot, monitor.stand!.center), pink), isFalse);
        expect(pixelAt(shot, monitor.stand!.center).a, greaterThan(0.9));
        // Clipped to the rounded screen: the corner outside the curve stays clear.
        expect(pixelAt(shot, monitor.screen.topLeft + const Offset(1, 1)).a, lessThan(0.2));
        picture.dispose();
      });
    });

    testWidgets('every shape and status paints, with or without a star', (tester) async {
      final names = [...lensbotShapes, ...legacyShapeToLensbot.keys, 'unknown'];
      for (final shape in names) {
        for (final status in BotStatus.values) {
          final recorder = ui.PictureRecorder();
          LensbotPainter(violet, shape: shape, star: true, status: status)
              .paint(Canvas(recorder), const Size(40, 40));
          recorder.endRecording().dispose();
        }
      }
    });
  });

  group('motion', () {
    Widget host(Widget child, {bool still = false}) => MaterialApp(
          home: Builder(
            builder: (context) => MediaQuery(
              data: MediaQuery.of(context).copyWith(disableAnimations: still),
              child: Center(child: child),
            ),
          ),
        );

    testWidgets('an animated avatar moves; with reduced motion it stands still', (tester) async {
      const bot = LensbotAvatar(avatar: Avatar(), status: BotStatus.onIt, animate: true);
      await tester.pumpWidget(host(bot));
      expect(tester.hasRunningAnimations, isTrue);
      await tester.pumpWidget(host(bot, still: true));
      await tester.pump();
      expect(tester.hasRunningAnimations, isFalse);
      final painter = tester.widget<CustomPaint>(find.descendant(
              of: find.byType(LensbotAvatar), matching: find.byType(CustomPaint)))
          .painter! as LensbotPainter;
      expect(painter.motion, MoodMotion.still);
      expect(painter.status, BotStatus.onIt);
      await tester.pumpWidget(host(const SizedBox()));
    });

    testWidgets('reduced motion keeps every mark: the still Stuck bot has its badge', (tester) async {
      await tester.runAsync(() async {
        final shot = await paintPixels(
            LensbotPainter(teal, status: BotStatus.stuck, motion: MoodMotion.still, shadow: false),
            96);
        expect(pixelAt(shot, badgeCentre(screenGeometry(ScreenKind.monitor)) + const Offset(-6, 0)),
            closeColour(Tokens.statusStuck));
      });
    });

    testWidgets('an avatar is still by default', (tester) async {
      await tester.pumpWidget(host(const LensbotAvatar(avatar: Avatar(), status: BotStatus.resting)));
      expect(tester.hasRunningAnimations, isFalse);
    });
  });

  testWidgets('lensbotPng draws the screenbot: its middle is the bot\'s colour', (tester) async {
    await tester.runAsync(() async {
      final png = await lensbotPng(colour: violet, shape: 'mochi', size: 64);
      final codec = await ui.instantiateImageCodec(png);
      final frame = await codec.getNextFrame();
      expect((frame.image.width, frame.image.height), (64, 64));
      final data = (await frame.image.toByteData(format: ui.ImageByteFormat.rawStraightRgba))!;
      // Below the eyes, in the screen's middle.
      final x = 32, y = 40;
      final i = (y * 64 + x) * 4;
      final c = Color.fromARGB(255, data.getUint8(i), data.getUint8(i + 1), data.getUint8(i + 2));
      expect(c, closeColour(violet));
      frame.image.dispose();
    });
  });
}
