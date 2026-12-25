import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/profile/approval_card.dart';
import 'package:roost_mobile/profile/bot_detail.dart';

import '../chat_mode_test.dart' show FakeBotServer, botJson, pumpWith;

/// The Permissions card fed from the live bot detail, as on the Settings page.
class _Host extends ConsumerWidget {
  const _Host();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final detail = ref.watch(botDetailProvider('b1')).valueOrNull;
    if (detail == null) return const SizedBox();
    return SingleChildScrollView(child: ApprovalCard(bot: detail));
  }
}

void main() {
  test('the approval modes keep their wire values and read as plain words', () {
    expect([for (final m in approvalModes) m.$1], ['ask', 'auto_edit', 'plan']);
    expect([for (final m in approvalModes) m.$2],
        ['Ask me first', 'Just do it', 'Show me a plan']);
    expect([for (final m in approvalModes) m.$3], [
      'Every change waits for your OK on a card.',
      'Ordinary changes happen at once, each with Undo. Risky ones still ask.',
      'It lists its changes on one card first. Accept runs them all.',
    ]);
  });

  testWidgets('reads as three questions, the topics in a closed fold',
      (tester) async {
    await pumpWith(tester, FakeBotServer(botJson()), const _Host());
    expect(find.text('Changing your things'), findsOneWidget);
    expect(find.text('Just do it'), findsOneWidget);
    expect(find.text('Show me a plan'), findsOneWidget);
    expect(find.text(approvalModes[1].$3), findsOneWidget);
    expect(find.text('On websites'), findsOneWidget);
    expect(find.text('Always asks'), findsOneWidget);
    expect(find.text(alwaysAsksLine), findsOneWidget);
    expect(alwaysAsksLine,
        'Paying by card, password and email changes, and anything in routines or from '
        'other bots always wait for your OK, whatever you pick above.');
    expect(find.text('Posting and sending'), findsNothing);
    expect(find.text('Also ask first about'), findsOneWidget);
    expect(find.text('Tasks'), findsNothing);

    await tester.tap(find.text('Also ask first about'));
    await tester.pumpAndSettle();
    for (final (_, label) in askTopicChoices) {
      expect(find.text(label), findsOneWidget);
    }
  });

  testWidgets('the questions come in order: things, websites, always asks',
      (tester) async {
    await pumpWith(tester, FakeBotServer(botJson()), const _Host());
    double y(String text) => tester.getTopLeft(find.text(text)).dy;
    expect(y('Changing your things'), lessThan(y('On websites')));
    expect(y('On websites'), lessThan(y('Always asks')));
    expect(y('Always asks'), lessThan(y('Also ask first about')));
  });

  testWidgets('Show me a plan sends the same mode value as before',
      (tester) async {
    final server = FakeBotServer(botJson());
    await pumpWith(tester, server, const _Host());
    await tester.tap(find.byKey(const Key('approval-mode-plan')));
    await tester.pumpAndSettle();
    expect(server.puts.single.data, {'mode': 'plan', 'ask_topics': ['files']});
    expect(find.text(approvalModes[2].$3), findsOneWidget);
  });

  testWidgets('Ask me first under Changing your things sends ask',
      (tester) async {
    final server = FakeBotServer(botJson());
    await pumpWith(tester, server, const _Host());
    await tester.tap(find.byKey(const Key('approval-mode-ask')));
    await tester.pumpAndSettle();
    expect(server.puts.single.data, {'mode': 'ask', 'ask_topics': ['files']});
  });

  testWidgets('a Mac Brave bot has no website question but still always asks',
      (tester) async {
    await pumpWith(
        tester, FakeBotServer(botJson(computer: 'mac_brave')), const _Host());
    expect(find.text('Changing your things'), findsOneWidget);
    expect(find.text('On websites'), findsNothing);
    expect(find.text('Always asks'), findsOneWidget);
  });
}
