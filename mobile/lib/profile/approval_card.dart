import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../chat/chat_mode.dart';
import '../purchases/purchases_repo.dart';
import '../theme/tokens.dart';
import '../widgets/profile_kit.dart';
import 'bot_detail.dart';

/// The approval mode under "Changing your things": wire value, label, the line
/// under it (docs/plans/2026-11-15-roost-permissions-plain.md). The wire
/// values never change; only the words do.
const approvalModes = <(String, String, String)>[
  ('ask', 'Ask me first', 'Every change waits for your OK on a card.'),
  ('auto_edit', 'Just do it',
      'Ordinary changes happen at once, each with Undo. Risky ones still ask.'),
  ('plan', 'Show me a plan',
      'It lists its changes on one card first. Accept runs them all.'),
];

const askTopicChoices = <(String, String)>[
  ('files', 'Files'), ('tasks', 'Tasks'), ('money', 'Money'),
  ('notes', 'Notes'), ('documents', 'Documents'), ('projects', 'Projects'),
  ('memory', 'Memory'), ('team', 'Team'), ('routines', 'Routines'),
];

const permissionsTitle = 'Permissions';
const changingThingsTitle = 'Changing your things';
const onWebsitesTitle = 'On websites';
const alwaysAsksTitle = 'Always asks';
const alsoAskTitle = 'Also ask first about';
const alwaysAsksLine = 'Paying by card, password and email changes, and anything in '
    'routines or from other bots always wait for your OK, whatever you pick above.';

/// The Permissions card: three plain questions (Changing your things, On
/// websites for a Linux computer, the fixed Always asks line), then the topic
/// switches folded under "Also ask first about". Every press saves at once.
class ApprovalCard extends ConsumerWidget {
  const ApprovalCard({super.key, required this.bot});

  final BotDetail bot;

  Future<void> _save(BuildContext context, WidgetRef ref, String mode,
      List<String> topics) {
    return attempt(
        context, () => saveApproval(ref, bot.id, mode: mode, topics: topics));
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final topics = bot.askTopics;
    // Null while it loads or when it can't be read: the line is left out, never a number Roost doesn't know.
    final spendLimit = ref.watch(spendLimitProvider).valueOrNull;
    final described =
        approvalModes.firstWhere((m) => m.$1 == bot.approvalMode, orElse: () => approvalModes[0]);
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      const _Question(changingThingsTitle),
      SegmentedButton<String>(
        showSelectedIcon: false,
        segments: [
          for (final (id, label, _) in approvalModes)
            ButtonSegment(
                value: id,
                label: Text(label,
                    key: Key('approval-mode-$id'), textAlign: TextAlign.center)),
        ],
        selected: {bot.approvalMode},
        onSelectionChanged: (s) => _save(context, ref, s.first, topics),
      ),
      Quiet(described.$3),
      if (bot.computer == 'linux') BrowsingRow(bot: bot),
      const _Question(alwaysAsksTitle),
      const Quiet(alwaysAsksLine),
      if (spendLimit != null)
        Quiet(buyingLine(
            buysOnYourWord(
                mode: bot.approvalMode,
                askTopics: topics,
                computer: bot.computer,
                limit: spendLimit),
            spendLimit)),
      _TopicFold(
          topics: topics,
          onChanged: (next) => _save(context, ref, bot.approvalMode, next)),
    ]);
  }
}

/// One question's heading inside the card.
class _Question extends StatelessWidget {
  const _Question(this.text);

  final String text;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(top: Tokens.space2, bottom: Tokens.space2),
        child: Text(text,
            style: const TextStyle(
                fontSize: Tokens.fsBody, fontWeight: FontWeight.w600)),
      );
}

/// "Also ask first about": the topic switches, closed until opened.
class _TopicFold extends StatelessWidget {
  const _TopicFold({required this.topics, required this.onChanged});

  final List<String> topics;
  final ValueChanged<List<String>> onChanged;

  List<String> _toggled(String t, bool on) =>
      on ? [...topics, t] : [for (final x in topics) if (x != t) x];

  @override
  Widget build(BuildContext context) => Theme(
        data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
        child: ExpansionTile(
          key: const Key('also-ask-fold'),
          tilePadding: EdgeInsets.zero,
          childrenPadding: EdgeInsets.zero,
          maintainState: false,
          title: const Text(alsoAskTitle,
              style: TextStyle(fontSize: Tokens.fsBody)),
          children: [
            for (final (id, label) in askTopicChoices)
              SwitchListTile(
                dense: true,
                contentPadding: EdgeInsets.zero,
                title: Text(label),
                value: topics.contains(id),
                onChanged: (on) => onChanged(_toggled(id, on)),
              ),
          ],
        ),
      );
}

/// On websites: Ask me first · Click freely · Click and check, the chosen one
/// explained (the same three as the chat's mode pill).
class BrowsingRow extends ConsumerWidget {
  const BrowsingRow({super.key, required this.bot});

  final BotDetail bot;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final current = chatModeOf(bot);
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      const _Question(onWebsitesTitle),
      SegmentedButton<ChatMode>(
        showSelectedIcon: false,
        segments: [
          for (final m in ChatMode.values)
            ButtonSegment(
                value: m,
                label: Text(chatModeLabel(m),
                    key: Key('website-mode-${m.name}'),
                    textAlign: TextAlign.center)),
        ],
        selected: {current},
        onSelectionChanged: (s) =>
            attempt(context, () => saveChatMode(ref, bot, s.first)),
      ),
      Quiet(chatModeExplanation(current)),
    ]);
  }
}
