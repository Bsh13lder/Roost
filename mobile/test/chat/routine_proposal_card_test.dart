import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/models.dart';
import 'package:roost_mobile/api/providers.dart';
import 'package:roost_mobile/api/session_store.dart';
import 'package:roost_mobile/chat/cards/card_router.dart';

import '../fake_adapter.dart';

/// Owner, 2026-12-03: "when I approve, the card stays like that; the summary is too big; make it like Grok".
const _long = 'Line one of what to do.\nLine two.\nLine three.\nLine four.\nLine five.\nLine six.';

Map<String, dynamic> _proposal(String state) => {
      'id': 'p1',
      'action': 'create',
      'state': state,
      'payload': {'name': 'Francis legal assistant (WhatsApp)', 'instructions': _long},
      'words': 'Every 15 minutes',
      'next': ['2026-12-03T13:45:00+00:00'],
      'tainted': false,
      'from_routine': false,
    };

Future<FakeAdapter> _pump(WidgetTester tester, String state) async {
  var current = state;
  final adapter = FakeAdapter((o) {
    if (o.path.endsWith('/approve')) current = 'approved';
    if (o.path.endsWith('/decline')) current = 'declined';
    return FakeAdapter.json(_proposal(current));
  });
  final container = ProviderContainer(overrides: [
    sessionStoreProvider.overrideWithValue(MemorySessionStore()),
    httpAdapterProvider.overrideWithValue(adapter),
  ]);
  addTearDown(container.dispose);
  final card = cardFor(Message(
    id: 'm1',
    threadId: 't1',
    role: 'bot',
    body: '{"proposal_id":"p1"}',
    seq: 1,
    createdAt: '2026-12-03T12:28:53+00:00',
    kind: 'routine_proposal',
  ))!;
  await tester.pumpWidget(UncontrolledProviderScope(
    container: container,
    child: MaterialApp(home: Scaffold(body: SingleChildScrollView(child: card))),
  ));
  await tester.pumpAndSettle();
  return adapter;
}

void main() {
  testWidgets('an open card is short: name, schedule, the next run, and the instructions folded', (tester) async {
    await _pump(tester, 'open');
    expect(find.text('Francis legal assistant (WhatsApp)'), findsOneWidget);
    expect(find.text('Every 15 minutes'), findsOneWidget);
    final what = tester.widget<Text>(find.byKey(const Key('routine-instructions')));
    expect(what.maxLines, 3);
    await tester.tap(find.text('Show all'));
    await tester.pump();
    expect(tester.widget<Text>(find.byKey(const Key('routine-instructions'))).maxLines, isNull);
    expect(find.text('Show less'), findsOneWidget);
  });

  testWidgets('Approve folds the card into one line, with no buttons left', (tester) async {
    await _pump(tester, 'open');
    await tester.tap(find.text('Approve'));
    await tester.pumpAndSettle();
    expect(find.text('Approve'), findsNothing);
    expect(find.text('✓ Routine on: Francis legal assistant (WhatsApp)'), findsOneWidget);
  });

  testWidgets('a decided card shows only its outcome after a reload', (tester) async {
    await _pump(tester, 'declined');
    expect(find.text('Approve'), findsNothing);
    expect(find.text('Declined: Francis legal assistant (WhatsApp)'), findsOneWidget);
  });
}
