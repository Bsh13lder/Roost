import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/models.dart';
import 'package:roost_mobile/api/providers.dart';
import 'package:roost_mobile/api/session_store.dart';
import 'package:roost_mobile/features/chat/message_view.dart';
import 'package:roost_mobile/util/app_time.dart';

import 'fake_adapter.dart';

const _iso = '2026-10-22T12:19:00+00:00';

Message _message(String kind, String body, {String role = 'bot'}) => Message(
      id: 'm-$kind',
      threadId: 't1',
      role: role,
      body: body,
      seq: 3,
      createdAt: _iso,
      kind: kind,
    );

Future<void> _pump(WidgetTester tester, Message m) async {
  final container = ProviderContainer(overrides: [
    sessionStoreProvider.overrideWithValue(MemorySessionStore()),
    httpAdapterProvider
        .overrideWithValue(FakeAdapter((o) => FakeAdapter.json([]))),
  ]);
  addTearDown(container.dispose);
  await tester.pumpWidget(UncontrolledProviderScope(
    container: container,
    child: MaterialApp(
        home: Scaffold(
            body: SingleChildScrollView(
                child: MessageView(message: m, text: m.body)))),
  ));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('a Report shows its time', (tester) async {
    final body = jsonEncode({
      'source': 'routine',
      'headline': 'Digest',
      'text': 'Three emails.',
      'tainted': false,
    });
    await _pump(tester, _message('report', body));
    expect(find.text(appClock(_iso)), findsOneWidget);
  });

  testWidgets('a card shows its time', (tester) async {
    await _pump(
        tester,
        _message('suggestion',
            jsonEncode({'name': 'Ledger', 'job': 'Keeps the books'})));
    expect(find.text(appClock(_iso)), findsWidgets);
  });

  testWidgets('your card-answer continue line shows its time', (tester) async {
    await _pump(tester, _message('card_answer', 'Carry on.', role: 'user'));
    expect(find.text(appClock(_iso)), findsOneWidget);
  });

  testWidgets('your own message keeps its time', (tester) async {
    await _pump(tester, _message('text', 'Hi', role: 'user'));
    expect(find.text(appClock(_iso)), findsOneWidget);
  });
}
