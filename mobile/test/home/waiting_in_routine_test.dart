import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:roost_mobile/api/providers.dart';
import 'package:roost_mobile/api/session_store.dart';
import 'package:roost_mobile/home/waiting_in_routine.dart';
import 'package:roost_mobile/live/live_connection.dart';

import '../fake_adapter.dart';

// Owner, 2026-12-22: a card's notification opens the bot's chat, where a routine's card never shows. The chat now
// says one waits and opens the run log that holds it.

const _line = 'Waiting for you in a routine';

Map<String, Object?> _card({String? routine, String bot = 'g'}) => {
      'id': 'c1', 'bot_id': bot, 'state': 'open', 'kind': 'ask', 'routine_id': routine,
      'steps': [
        {'title': "Click 'ic-call'"}
      ],
    };

Future<ProviderContainer> _pump(WidgetTester tester, List<Object> Function() cards) async {
  final container = ProviderContainer(overrides: [
    sessionStoreProvider.overrideWithValue(MemorySessionStore()
      ..url = 'http://127.0.0.1:18800'
      ..token = 'tok'),
    httpAdapterProvider.overrideWithValue(FakeAdapter((_) => FakeAdapter.json(cards()))),
  ]);
  final router = GoRouter(routes: [
    GoRoute(path: '/', builder: (_, _) => const Scaffold(body: WaitingInRoutine(botId: 'g'))),
    GoRoute(
        path: '/bots/:b/routines/:r/log',
        builder: (_, s) => Scaffold(body: Text('log of ${s.pathParameters['r']}'))),
  ]);
  addTearDown(container.dispose);
  addTearDown(router.dispose);
  await tester.pumpWidget(
      UncontrolledProviderScope(container: container, child: MaterialApp.router(routerConfig: router)));
  await tester.pumpAndSettle();
  return container;
}

void main() {
  testWidgets("a routine's waiting card is one line in the chat that opens its run log", (tester) async {
    await _pump(tester, () => [_card(routine: 'r1')]);

    await tester.tap(find.text(_line));
    await tester.pumpAndSettle();

    expect(find.text('log of r1'), findsOneWidget);
  });

  testWidgets("the chat's own card, or another bot's, shows no line", (tester) async {
    await _pump(tester, () => [_card(), _card(routine: 'r1', bot: 'other')]);

    expect(find.text(_line), findsNothing);
  });

  testWidgets('the line comes and goes with the card', (tester) async {
    var cards = <Object>[];
    final container = await _pump(tester, () => cards);
    expect(find.text(_line), findsNothing);

    for (final open in [true, false]) {
      cards = [if (open) _card(routine: 'r1')];
      container.read(frameBusProvider).add({'type': 'approval_card'});
      await tester.pump(const Duration(milliseconds: 50)); // the frame, then the reload it starts
      await tester.pump(const Duration(milliseconds: 50));
      await tester.pumpAndSettle();
      expect(find.text(_line), open ? findsOneWidget : findsNothing);
    }
  });
}
