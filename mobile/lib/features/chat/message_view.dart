import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../api/models.dart';
import '../../theme/accent.dart';
import '../../theme/tokens.dart';
import '../../chat/bot_markdown.dart';
import '../../chat/cards/card_base.dart' show FailurePill, decodeBody;
import 'failure_fold.dart';
import '../../chat/cards/card_router.dart';
import '../../chat/cards/report_bubble.dart';
import '../../chat/message_actions.dart';
import '../../chat/message_tools.dart';
import '../../chat/reactions.dart';
import '../../chat/mentions.dart';
import '../../chat/project_tokens.dart';
import '../../chat/web_mark.dart';
import '../../board/projects/project_page.dart';
import '../../board/tasks/task_repo.dart';
import '../../util/app_time.dart';
import '../../voice/voice_widgets.dart';
import '../../media/file_chip.dart';
import '../../media/message_media.dart';

/// Kinds drawn as an ordinary chat message. Cards and special lines come from
/// `cardFor`; every other kind shows as one quiet line.
const _plainKinds = {'text'};

/// Cards, Reports and your own card-answer line carry their time under them;
/// the other quiet lines (memory notes, activity) do not.
const _timedCardKinds = {
  'report',
  'approval',
  'stuck',
  'bot_created',
  'suggestion',
  'model_suggestion',
  'skill_proposal',
  'instructions_proposal',
  'routine_proposal',
  'connector_request',
  'card_answer',
};

class MessageView extends StatelessWidget {
  const MessageView({
    super.key,
    required this.message,
    required this.text,
    this.answers = const {},
    this.repeats = 1,
    this.reaction,
    this.onReact,
    this.onReply,
    this.onReadAloud,
    this.reading = false,
  });

  final Message message;

  /// The body, or the text streamed so far.
  final String text;

  /// Each approval card's answer words, by card id.
  final Map<String, String> answers;

  /// How many identical failure lines this one stands for.
  final int repeats;
  final String? reaction;
  final ReactCallback? onReact;
  final void Function(Message message)? onReply;

  /// Read aloud / Stop reading in the long-press menu (a bot reply, while
  /// voice runs); [reading] is true while this message plays.
  final void Function(Message message)? onReadAloud;
  final bool reading;

  @override
  Widget build(BuildContext context) {
    if (message.kind == 'reaction') return const SizedBox.shrink();
    if (_isReport) return _report(context);
    if (isFailureLine(message)) {
      return FailurePill(text.trim(), count: repeats);
    }
    final card = cardFor(message, answers: answers, onReply: onReply);
    final quiet = card == null &&
        (!_plainKinds.contains(message.kind) || message.role == 'activity');
    if (card != null || quiet) {
      final shown = card ?? _QuietLine(_quietText(message, text));
      if (!_timedCardKinds.contains(message.kind)) return shown;
      // Every Report, card and your own continue line shows when it came
      // (2026-11-27), quietly under it.
      final timed = Column(
        crossAxisAlignment: quiet
            ? CrossAxisAlignment.center
            : CrossAxisAlignment.start,
        children: [
          shown,
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: Tokens.space4),
            child: _Time(message.createdAt),
          ),
        ],
      );
      return timed;
    }
    final react = onReact == null || message.seq == 0 ? null : _react;
    final reply = onReply != null && canReplyTo(message)
        ? () => onReply!(message)
        : null;
    final body = message.fromUser
        ? _UserBubble(message)
        : _BotReply(message, text,
            onCopy: () => _copy(context), onReply: reply, onReact: react);
    return _framed(context, body,
        reply: reply, react: react, copyText: message.fromUser ? null : text);
  }

  /// A message with its long-press menu, its tapback and Reply by swipe.
  Widget _framed(BuildContext context, Widget body,
      {VoidCallback? reply, void Function(BuildContext anchor)? react, String? copyText}) {
    final tapback = reaction == null || !reactionGlyphs.containsKey(reaction)
        ? null
        : reaction;
    final shown = GestureDetector(
      behavior: HitTestBehavior.opaque,
      onLongPress: message.seq == 0
          ? null
          : () => showMessageActions(
              context,
              message: message,
              reaction: reaction,
              onReact: onReact,
              onReply: onReply,
              copyText: copyText,
              onReadAloud: onReadAloud,
              reading: reading,
            ),
      child: Column(
        crossAxisAlignment: message.fromUser
            ? CrossAxisAlignment.end
            : CrossAxisAlignment.start,
        children: [
          body,
          if (tapback != null)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: Tokens.space4),
              child: ReactionPill(reaction: tapback, onTap: react),
            ),
        ],
      ),
    );
    return SwipeToReply(onReply: reply, child: shown);
  }

  bool get _isReport =>
      message.kind == 'report' &&
      decodeBody(message.body)?['headline'] is String;

  /// A Report looks and answers like any bot message: the same row of time,
  /// Copy, Reply, React and speaker under it (owner, 2026-12-04).
  Widget _report(BuildContext context) {
    final react = onReact == null || message.seq == 0 ? null : _react;
    final reply = onReply != null && canReplyTo(message)
        ? () => onReply!(message)
        : null;
    final words = _reportText();
    final tools = message.seq > 0
        ? MessageToolRow(
            messageId: message.id,
            time: _Time(message.createdAt),
            onCopy: () => _copy(context, words),
            onReply: reply,
            onReact: react,
            trailing:
                SpeakButton(threadId: message.threadId, messageId: message.id),
          )
        : null;
    return _framed(context,
        ReportBubble(key: ValueKey('card-${message.id}'), message: message, tools: tools),
        reply: reply, react: react, copyText: words);
  }

  String _reportText() {
    final d = decodeBody(message.body);
    final text = d?['text'];
    return text is String && text.isNotEmpty ? text : quoteSource(message);
  }

  /// The reaction bar over [anchor]; picking the current one clears it.
  Future<void> _react(BuildContext anchor) async {
    final picked = await showReactionBar(anchor, current: reaction);
    if (picked == null) return;
    onReact?.call(message, picked.isEmpty ? null : picked);
  }

  /// Copies what the chat shows (a streamed reply's text so far).
  Future<void> _copy(BuildContext context, [String? words]) async {
    await Clipboard.setData(ClipboardData(text: words ?? text));
    if (context.mounted) {
      ScaffoldMessenger.maybeOf(context)
          ?.showSnackBar(const SnackBar(content: Text('Copied')));
    }
  }
}

String _quietText(Message m, String text) {
  final body = text.trim();
  if (body.isNotEmpty && !body.startsWith('{') && !body.startsWith('[')) {
    return body;
  }
  return 'Open this on the web for now.';
}

class _QuietLine extends StatelessWidget {
  const _QuietLine(this.text);
  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(
      vertical: Tokens.space2,
      horizontal: Tokens.space6,
    ),
    child: Text(
      text,
      textAlign: TextAlign.center,
      style: const TextStyle(color: Tokens.textFaint, fontSize: Tokens.fsLabel),
    ),
  );
}

class _UserBubble extends ConsumerWidget {
  const _UserBubble(this.message);
  final Message message;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final projects = [
      for (final p in ref.watch(taskProjectsProvider).valueOrNull ?? const [])
        MentionOption(p.id, p.name),
    ];
    return Align(
      alignment: Alignment.centerRight,
      child: Container(
        margin: const EdgeInsets.fromLTRB(
          Tokens.space8 * 2,
          Tokens.space1,
          Tokens.space3,
          Tokens.space1,
        ),
        padding: const EdgeInsets.symmetric(
          horizontal: Tokens.space3,
          vertical: Tokens.space2,
        ),
        decoration: BoxDecoration(
          color: Tokens.raised,
          borderRadius: BorderRadius.circular(Tokens.radiusLg),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.end,
          children: [
            if (message.replyQuote != null)
              ReplyQuote(
                quote: message.replyQuote!,
                tainted: message.replyTainted,
              ),
            MessageMedia(media: message.media),
            MessageFiles(files: message.files),
            if (message.body.trim().isNotEmpty) ProjectText(message.body, projects: projects),
            _Time(message.createdAt),
          ],
        ),
      ),
    );
  }
}

class _BotReply extends StatelessWidget {
  const _BotReply(this.message, this.text,
      {this.onCopy, this.onReply, this.onReact});
  final Message message;
  final String text;
  final VoidCallback? onCopy;
  final VoidCallback? onReply;
  final void Function(BuildContext anchor)? onReact;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(
        Tokens.space4,
        Tokens.space1,
        Tokens.space8,
        Tokens.space1,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (message.replyQuote != null)
            ReplyQuote(
              quote: message.replyQuote!,
              tainted: message.replyTainted,
            ),
          // A screenshot the bot sent is Roost's own picture, never one a page linked.
          MessageMedia(media: message.media),
            MessageFiles(files: message.files),
          // No raw HTML is drawn and no image is ever fetched.
          BotMarkdown(text),
          // The web mark sits quietly under the text, never above it.
          if (message.tainted && message.seq > 0) const WebMark(),
          // Its time and tools sit under it, always shown (2026-11-30).
          if (message.seq > 0)
            MessageToolRow(
              messageId: message.id,
              time: _Time(message.createdAt),
              onCopy: onCopy,
              onReply: onReply,
              onReact: onReact,
              trailing: SpeakButton(
                  threadId: message.threadId, messageId: message.id),
            ),
        ],
      ),
    );
  }
}

class _Time extends StatelessWidget {
  const _Time(this.iso);
  final String iso;

  @override
  Widget build(BuildContext context) {
    if (iso.isEmpty) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(top: Tokens.space1),
      child: Text(
        appClock(iso),
        style: const TextStyle(
          color: Tokens.textFaint,
          fontSize: Tokens.fsCaption,
        ),
      ),
    );
  }
}

/// Your own words, each "#Project Name" you picked drawn as a chip that opens
/// that project's page (2026-10-26); an unknown "#word" stays text.
class ProjectText extends StatelessWidget {
  const ProjectText(this.text, {super.key, required this.projects});
  final String text;
  final List<MentionOption> projects;

  @override
  Widget build(BuildContext context) {
    final parts = splitProjectTokens(text, projects);
    return Text.rich(
      TextSpan(
        children: [
          for (final p in parts)
            if (p.project == null)
              TextSpan(text: p.text)
            else
              WidgetSpan(
                alignment: PlaceholderAlignment.middle,
                child: _ProjectChip(project: p.project!),
              ),
        ],
      ),
      style: const TextStyle(fontSize: Tokens.fsLead),
    );
  }
}

class _ProjectChip extends StatelessWidget {
  const _ProjectChip({required this.project});
  final MentionOption project;

  @override
  Widget build(BuildContext context) {
    final accent = AccentColors.of(context);
    return Semantics(
      label: 'Project ${project.name}',
      button: true,
      excludeSemantics: true,
      child: GestureDetector(
        key: Key('project-chip-${project.id}'),
        onTap: () => Navigator.of(context).push(
          MaterialPageRoute<void>(
            builder: (_) => ProjectPage(projectId: project.id),
          ),
        ),
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 1),
          decoration: BoxDecoration(
            color: accent.tint,
            borderRadius: BorderRadius.circular(Tokens.radiusSm),
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(Icons.folder_outlined, size: 14, color: accent.soft),
              const SizedBox(width: 3),
              Text(
                project.name,
                style: TextStyle(
                  fontSize: Tokens.fsLead,
                  fontWeight: FontWeight.w600,
                  color: accent.soft,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
