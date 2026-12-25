import 'dart:convert';

import 'package:dio/dio.dart' show RequestOptions;
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/providers.dart';
import 'package:roost_mobile/api/session_store.dart';
import 'package:roost_mobile/chat/cards/approval_cards.dart';
import 'package:roost_mobile/routines/run_log_screen.dart';
import 'package:roost_mobile/util/app_time.dart';

import '../fake_adapter.dart';

// Owner, 2026-12-22: a tap on "Gela · Asking you" in My turn opened the run log at its top, with the card under 200
// older messages. A card that waits is now the first thing there.

Map<String, dynamic> _card(String id, String routine, String title, {String state = 'open'}) => {
      'id': id, 'bot_id': 'g', 'thread_id': 't1', 'kind': 'ask', 'state': state, 'tainted': false,
      'session_offer': false, 'created_at': '2026-12-22T22:02:52Z', 'closed_at': null, 'routine_id': routine,
      'steps': [
        {'title': title, 'tool': 'click', 'topic': 'browsing', 'rows': <Object>[]}
      ],
    };

Map<String, dynamic> _message(int seq, String kind, String body) => {
      'id': 'm$seq', 'thread_id': 't1', 'seq': seq, 'role': 'bot', 'kind': kind, 'body': body,
      'created_at': '2026-12-22T22:02:52Z', 'tainted': false,
    };

Future<void> _open(WidgetTester tester, List<Map<String, dynamic>> approvals) async {
  setAppZone('Europe/Madrid');
  FakeReply answer(RequestOptions o) {
    final path = o.uri.path;
    if (path == '/api/bots/g/routines') {
      return FakeAdapter.json({
        'routines': [
          {'id': 'r1', 'name': 'Watch family chat', 'thread_id': 't1'}
        ]
      });
    }
    if (path == '/api/routines/r1/runs') return FakeAdapter.json({'runs': <Object>[]});
    if (path == '/api/threads/t1/messages') {
      return FakeAdapter.json([
        for (var i = 1; i <= 60; i++) _message(i, 'text', 'Old line $i'),
        _message(61, 'approval', jsonEncode({'card_id': 'c1', 'kind': 'ask', 'steps': ["Click 'ic-call'"]})),
      ]);
    }
    if (path == '/api/approvals') return FakeAdapter.json(approvals);
    for (final card in approvals) {
      if (path == '/api/approvals/${card['id']}') return FakeAdapter.json(card);
    }
    return FakeAdapter.json(<Object>[]);
  }

  await tester.pumpWidget(ProviderScope(
    overrides: [
      sessionStoreProvider.overrideWithValue(MemorySessionStore()
        ..url = 'http://127.0.0.1:18800'
        ..token = 'tok'),
      httpAdapterProvider.overrideWithValue(FakeAdapter(answer)),
    ],
    child: const MaterialApp(home: RunLogScreen(botId: 'g', routineId: 'r1')),
  ));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('a waiting card shows at the top of its run log, with its buttons', (tester) async {
    await _open(tester, [_card('c1', 'r1', "Click 'ic-call'")]);

    expect(find.text('Waiting for you'), findsOneWidget);
    expect(find.byType(ApprovalMessageCard), findsOneWidget);
    expect(find.text('Allow'), findsOneWidget);
    expect(find.text("Don't allow"), findsOneWidget);
  });

  testWidgets('the pinned card is not drawn a second time at the bottom', (tester) async {
    await _open(tester, [_card('c1', 'r1', "Click 'ic-call'")]);
    await tester.scrollUntilVisible(find.text('Old line 60'), 600, scrollable: find.byType(Scrollable).first);
    await tester.drag(find.byType(Scrollable).first, const Offset(0, -2000));
    await tester.pumpAndSettle();

    expect(find.byType(ApprovalMessageCard), findsNothing);
  });

  testWidgets("another routine's card, or none, pins nothing", (tester) async {
    await _open(tester, [_card('c2', 'r2', 'Open news.example')]);

    expect(find.text('Waiting for you'), findsNothing);
    expect(find.byType(ApprovalMessageCard), findsNothing);
  });
}
