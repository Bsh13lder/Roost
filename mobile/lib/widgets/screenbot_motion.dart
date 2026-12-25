import 'dart:async';
import 'dart:math' as math;
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../api/models.dart';
import 'lensbot.dart';
import 'screenbot_mood.dart';
import 'screenbot_picture.dart';

/// A bot's avatar: its screenbot in its colour and status, the main bot's star, and its own picture
/// on the screen when it has one. Still unless [animate]; still too when the phone asks for less
/// motion, and every state stays readable then. With [stillAtRest] (Home) it moves only while it
/// works, asks or struggles, and for a happy hop with ^ ^ eyes when a run finishes (All good).
class LensbotAvatar extends StatelessWidget {
  const LensbotAvatar({
    super.key,
    required this.avatar,
    this.size = 56,
    this.star = false,
    this.status = BotStatus.resting,
    this.activity,
    this.animate = false,
    this.stillAtRest = false,
  });

  final Avatar avatar;
  final double size;
  final bool star;
  final BotStatus status;

  /// The bot's status line (a Stuck bot waiting for a sign-in shows the calm wait).
  final String? activity;
  final bool animate;
  final bool stillAtRest;

  @override
  Widget build(BuildContext context) {
    final path = avatar.picture;
    if (!isAvatarPicturePath(path)) return _MovingBot(bot: this);
    return Consumer(
      builder: (context, ref, _) =>
          _MovingBot(bot: this, picture: ref.watch(avatarPictureProvider(path!)).valueOrNull),
    );
  }
}

class _MovingBot extends StatefulWidget {
  const _MovingBot({required this.bot, this.picture});

  final LensbotAvatar bot;
  final ui.Image? picture;

  @override
  State<_MovingBot> createState() => _MovingBotState();
}

class _MovingBotState extends State<_MovingBot> with SingleTickerProviderStateMixin {
  late final AnimationController _c = AnimationController(
      vsync: this, duration: Duration(milliseconds: (moodCycleSeconds * 1000).round()));

  DateTime? _happySince;
  Timer? _happyEnd;

  bool get _happy => _happySince != null;

  bool get _moves {
    final b = widget.bot;
    if (!b.animate || (MediaQuery.maybeDisableAnimationsOf(context) ?? false)) return false;
    final quiet = b.status == BotStatus.resting || b.status == BotStatus.offDuty;
    return !b.stillAtRest || !quiet || _happy;
  }

  void _sync() {
    if (!_moves) {
      _c.stop();
    } else if (!_c.isAnimating) {
      _c.repeat();
    }
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _sync();
  }

  @override
  void didUpdateWidget(_MovingBot old) {
    super.didUpdateWidget(old);
    final was = old.bot.status;
    final done = (was == BotStatus.onIt || was == BotStatus.askingYou) && widget.bot.status == BotStatus.resting;
    if (done && widget.bot.animate) _startHappy();
    _sync();
  }

  /// All good: a run just finished; ^ ^ eyes and a hop for [_happyFor].
  void _startHappy() {
    _happySince = DateTime.now();
    _happyEnd?.cancel();
    _happyEnd = Timer(_happyFor, () {
      if (!mounted) return;
      setState(() => _happySince = null);
      _sync();
    });
  }

  MoodMotion _happyMotion() {
    final t = DateTime.now().difference(_happySince!).inMilliseconds / _hopMs;
    final hop = t < 1 ? math.sin(math.pi * t) : 0.0;
    return MoodMotion(dy: -_hopHeight * hop, scale: 1 + 0.04 * hop);
  }

  @override
  void dispose() {
    _happyEnd?.cancel();
    _c.dispose();
    super.dispose();
  }

  Widget _paint(MoodMotion motion) {
    final b = widget.bot;
    return CustomPaint(
      size: Size.square(b.size),
      painter: LensbotPainter(b.avatar.colour,
          shape: b.avatar.shape,
          star: b.star,
          status: b.status,
          activity: b.activity,
          motion: motion,
          happy: _happy,
          picture: widget.picture),
    );
  }

  @override
  Widget build(BuildContext context) {
    final b = widget.bot;
    final mood = moodOf(b.status, activity: b.activity);
    return SizedBox.square(
      dimension: b.size,
      child: _moves
          ? AnimatedBuilder(
              animation: _c,
              builder: (_, _) =>
                  _paint(_happy ? _happyMotion() : moodMotion(mood, _c.value * moodCycleSeconds)))
          : _paint(MoodMotion.still),
    );
  }
}

const _happyFor = Duration(milliseconds: 2800);
const _hopMs = 600.0;
const _hopHeight = 6.0;
