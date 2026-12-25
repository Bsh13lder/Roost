import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/models.dart';
import 'package:roost_mobile/api/providers.dart';
import 'package:roost_mobile/api/session_store.dart';
import 'package:roost_mobile/chat/message_actions.dart';
import 'package:roost_mobile/features/chat/message_view.dart';

import '../fake_adapter.dart';

// You can reply to a watcher's Report to tell the bot what to do about it
// (owner, 2026-12-04: "there is no reply possibility").
const _body =
    '{"source":"routine","headline":"Garden shop, 15:30: water twice a week","text":"Garden shop, 15:30: water twice a week\\n- until spring","routine_id":"r1","routine_name":"WhatsApp watch"}';

Message _report({int seq = 4}) => Message(
      id: 'm-report',
      threadId: 't1',
      role: 'bot',
      body: _body,
      seq: seq,
      createdAt: '2026-12-04T12:00:00+00:00',
      kind: 'report',
    );

Future<void> _pump(WidgetTester tester, Message m,
    {void Function(Message)? onReply, bool reactions = false}) async {
  final container = ProviderContainer(overrides: [
    sessionStoreProvider.overrideWithValue(MemorySessionStore()),
    httpAdapterProvider
        .overrideWithValue(FakeAdapter((o) => FakeAdapter.json({}))),
  ]);
  addTearDown(container.dispose);
  await tester.pumpWidget(UncontrolledProviderScope(
    container: container,
    child: MaterialApp(
        home: Scaffold(
            body: MessageView(
                message: m,
                text: m.body,
                onReply: onReply,
                onReact: reactions ? (_, _) {} : null))),
  ));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('a Report has a Reply button that quotes it', (tester) async {
    Message? quoted;
    await _pump(tester, _report(), onReply: (m) => quoted = m);
    await tester.tap(find.byKey(const Key('tool-reply-m-report')));
    await tester.pumpAndSettle();
    expect(quoted?.id, 'm-report');
  });

  testWidgets('a long press on a Report offers Reply', (tester) async {
    Message? quoted;
    await _pump(tester, _report(), onReply: (m) => quoted = m);
    await tester.longPress(find.textContaining('WhatsApp watch'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Reply'));
    await tester.pumpAndSettle();
    expect(quoted?.id, 'm-report');
  });

  testWidgets('with nowhere to reply there is no Reply', (tester) async {
    await _pump(tester, _report());
    expect(find.byKey(const Key('tool-reply-m-report')), findsNothing);
  });

  testWidgets('a Report not stored yet has no Reply', (tester) async {
    await _pump(tester, _report(seq: 0), onReply: (_) {});
    expect(find.byKey(const Key('tool-reply-m-report')), findsNothing);
  });

  testWidgets('a Report has the same row as any bot message, time included',
      (tester) async {
    await _pump(tester, _report(), onReply: (_) {}, reactions: true);
    for (final tool in ['copy', 'reply', 'react']) {
      expect(find.byKey(Key('tool-$tool-m-report')), findsOneWidget);
    }
    expect(find.textContaining('WhatsApp watch'), findsOneWidget);
    expect(find.text('Run log ›'), findsOneWidget);
  });

  test('a Report is quoted by its headline, never its JSON', () {
    expect(quoteSource(_report()), 'Garden shop, 15:30: water twice a week');
  });
}
