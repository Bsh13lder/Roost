import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../theme/tokens.dart';
import 'reactions.dart';

/// How far a message slides before a swipe counts as Reply.
const swipeReplyThreshold = 56.0;
const _swipeReplyMax = 72.0;
const _toolSize = 30.0;
const _toolIcon = 17.0;

/// The quiet row under a bot's reply, always shown (like Grok's): its time,
/// then Copy, Reply, React and [trailing] (the speaker). Each tool is left
/// out when its callback is null.
class MessageToolRow extends StatelessWidget {
  const MessageToolRow({
    super.key,
    required this.messageId,
    required this.time,
    this.onCopy,
    this.onReply,
    this.onReact,
    this.trailing,
  });

  final String messageId;
  final Widget time;
  final VoidCallback? onCopy;
  final VoidCallback? onReply;

  /// Opens the reaction bar, anchored to the React button.
  final void Function(BuildContext anchor)? onReact;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        time,
        const SizedBox(width: Tokens.space1),
        if (onCopy != null)
          _Tool(
            key: Key('tool-copy-$messageId'),
            tooltip: 'Copy',
            icon: Icons.copy_rounded,
            onTap: onCopy!,
          ),
        if (onReply != null)
          _Tool(
            key: Key('tool-reply-$messageId'),
            tooltip: 'Reply',
            icon: Icons.reply_rounded,
            onTap: onReply!,
          ),
        if (onReact != null)
          Builder(
            builder: (anchor) => _Tool(
              key: Key('tool-react-$messageId'),
              tooltip: 'React',
              icon: Icons.add_reaction_outlined,
              onTap: () => onReact!(anchor),
            ),
          ),
        ?trailing,
      ],
    );
  }
}

class _Tool extends StatelessWidget {
  const _Tool({
    super.key,
    required this.tooltip,
    required this.icon,
    required this.onTap,
  });
  final String tooltip;
  final IconData icon;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => SizedBox(
    width: _toolSize,
    height: _toolSize,
    child: IconButton(
      padding: EdgeInsets.zero,
      iconSize: _toolIcon,
      tooltip: tooltip,
      color: Tokens.textFaint,
      icon: Icon(icon),
      onPressed: onTap,
    ),
  );
}

/// The five tapbacks in a small floating bar just above [anchor]. Returns
/// the picked key, `''` to clear the current one, or null when dismissed.
Future<String?> showReactionBar(BuildContext anchor, {String? current}) {
  final box = anchor.findRenderObject() as RenderBox?;
  final origin = box?.localToGlobal(Offset.zero) ?? Offset.zero;
  return showGeneralDialog<String>(
    context: anchor,
    barrierDismissible: true,
    barrierLabel: 'Close reactions',
    barrierColor: Colors.transparent,
    transitionDuration: const Duration(milliseconds: 140),
    pageBuilder: (dialog, _, _) {
      final width = MediaQuery.sizeOf(dialog).width;
      final left = (origin.dx - Tokens.space8).clamp(
        Tokens.space2,
        (width - 260).clamp(Tokens.space2, width),
      );
      final top = (origin.dy - 56).clamp(Tokens.space8, double.infinity);
      return Stack(
        children: [
          Positioned(
            left: left,
            top: top,
            child: _ReactionBar(current: current),
          ),
        ],
      );
    },
    transitionBuilder: (_, animation, _, child) => ScaleTransition(
      scale: CurvedAnimation(parent: animation, curve: Curves.easeOutBack),
      child: FadeTransition(opacity: animation, child: child),
    ),
  );
}

class _ReactionBar extends StatelessWidget {
  const _ReactionBar({this.current});
  final String? current;

  @override
  Widget build(BuildContext context) => Material(
    key: const Key('reaction-bar'),
    color: Tokens.overlay,
    elevation: 6,
    borderRadius: BorderRadius.circular(Tokens.radiusLg),
    child: Padding(
      padding: const EdgeInsets.symmetric(horizontal: Tokens.space1),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          for (final e in reactionGlyphs.entries)
            IconButton(
              key: Key('react-${e.key}'),
              tooltip: e.value.label,
              isSelected: current == e.key,
              onPressed: () =>
                  Navigator.pop(context, current == e.key ? '' : e.key),
              icon: Text(e.value.glyph, style: const TextStyle(fontSize: 22)),
            ),
        ],
      ),
    ),
  );
}

/// A message's tapback as a small pill that pops in when it appears or
/// changes; tapping it opens the bar again.
class ReactionPill extends StatelessWidget {
  const ReactionPill({super.key, required this.reaction, this.onTap});
  final String reaction;
  final void Function(BuildContext anchor)? onTap;

  @override
  Widget build(BuildContext context) {
    final glyph = reactionGlyphs[reaction];
    if (glyph == null) return const SizedBox.shrink();
    final reduce = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
    return Semantics(
      label: 'Reaction: ${glyph.label}',
      button: onTap != null,
      excludeSemantics: true,
      child: TweenAnimationBuilder<double>(
        key: ValueKey(reaction),
        tween: Tween(begin: reduce ? 1 : 0.4, end: 1),
        duration: Duration(milliseconds: reduce ? 1 : 320),
        curve: Curves.elasticOut,
        builder: (_, scale, child) =>
            Transform.scale(scale: scale, child: child),
        child: GestureDetector(
          onTap: onTap == null ? null : () => onTap!(context),
          child: Container(
            key: const Key('tapback'),
            margin: const EdgeInsets.only(top: 2),
            padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
            decoration: BoxDecoration(
              color: Tokens.raised,
              border: Border.all(color: Tokens.borderStrong),
              borderRadius: BorderRadius.circular(Tokens.radiusLg),
            ),
            child: Text(glyph.glyph, style: const TextStyle(fontSize: 15)),
          ),
        ),
      ),
    );
  }
}

/// Slide a message to the right to reply to it (a light tick when it counts).
/// It reads raw pointer moves, not the gesture arena, so a swipe that starts
/// on a reply's selectable words still counts; only a quick, mostly sideways
/// move does, so scrolling and a long-press selection are left alone.
class SwipeToReply extends StatefulWidget {
  const SwipeToReply({super.key, required this.child, this.onReply});
  final Widget child;
  final VoidCallback? onReply;

  @override
  State<SwipeToReply> createState() => _SwipeToReplyState();
}

const _swipeStartPx = 12.0;
const _swipeStartWindow = Duration(milliseconds: 300);

class _SwipeToReplyState extends State<SwipeToReply> {
  Offset? _start;
  DateTime? _downAt;
  bool _tracking = false;
  double _dx = 0;

  void _down(PointerDownEvent e) {
    _start = e.position;
    _downAt = DateTime.now();
    _tracking = false;
  }

  void _move(PointerMoveEvent e) {
    final start = _start;
    if (start == null) return;
    final d = e.position - start;
    if (!_tracking) {
      final quick = DateTime.now().difference(_downAt!) < _swipeStartWindow;
      if (!quick || d.dx < _swipeStartPx || d.dx < 2 * d.dy.abs()) {
        if (!quick || d.distance > _swipeStartPx) _start = null;
        return;
      }
      _tracking = true;
    }
    final next = d.dx.clamp(0.0, _swipeReplyMax);
    if (_dx < swipeReplyThreshold && next >= swipeReplyThreshold) {
      HapticFeedback.selectionClick();
    }
    setState(() => _dx = next);
  }

  void _up(PointerEvent _) {
    if (_tracking && _dx >= swipeReplyThreshold) widget.onReply?.call();
    _start = null;
    _tracking = false;
    if (_dx != 0) setState(() => _dx = 0);
  }

  @override
  Widget build(BuildContext context) {
    if (widget.onReply == null) return widget.child;
    return Listener(
      onPointerDown: _down,
      onPointerMove: _move,
      onPointerUp: _up,
      onPointerCancel: _up,
      child: Stack(
        alignment: Alignment.centerLeft,
        children: [
          if (_dx > 0)
            Padding(
              padding: const EdgeInsets.only(left: Tokens.space3),
              child: Opacity(
                opacity: (_dx / swipeReplyThreshold).clamp(0.0, 1.0),
                child: const Icon(
                  Icons.reply_rounded,
                  size: 20,
                  color: Tokens.textSecondary,
                ),
              ),
            ),
          Transform.translate(offset: Offset(_dx, 0), child: widget.child),
        ],
      ),
    );
  }
}
