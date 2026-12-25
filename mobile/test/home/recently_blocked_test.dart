import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:roost_mobile/api/models.dart';
import 'package:roost_mobile/api/providers.dart';
import 'package:roost_mobile/api/session_store.dart';
import 'package:roost_mobile/home/my_turn.dart';
import 'package:roost_mobile/home/recently_blocked.dart';
import 'package:roost_mobile/live/live_connection.dart';

import '../fake_adapter.dart';

class _Bots extends LiveController {
  @override
  LiveState build() => const LiveState(
    bots: {
      'g': Bot(
        id: 'g',
        name: 'Gela',
        avatar: Avatar(),
        status: BotStatus.resting,
      ),
    },
  );
}

Map<String, dynamic> _b(
  String id,
  String at, {
  String title = 'Delete a task',
}) => {
  'id': id,
  'bot_id': 'g',
  'source': 'routine',
  'title': title,
  'where': 'Morning news',
  'thread_id': 't',
  'may_allow': true,
  'tainted': true,
  'created_at': at,
};

void main() {
  test(
    'Recently blocked lists the server\'s blocked rows newest first',
    () async {
      final rows = parseBlocked(
        {
          'blocked': [
            _b('old', '2026-11-24T10:00:00+00:00', title: 'Old'),
            _b('new', '2026-11-25T10:00:00+00:00', title: 'New'),
          ],
        },
        {'g': 'Gela'},
      );
      expect([for (final r in rows) r.id], ['new', 'old']);
      expect(rows.first.line, 'Gela skipped: New · Morning news');
      expect(parseBlocked({'rows': []}, {'g': 'Gela'}), isEmpty);
    },
  );

  testWidgets('My turn draws the section with chips', (tester) async {
    final adapter = FakeAdapter(
      (o) => switch (o.uri.path) {
        '/api/my-turn' => FakeAdapter.json({
          'rows': [
            {'kind': 'routine_skip', 'id': 'new', 'bot_id': 'g', 'text': 'dup'},
          ],
          'blocked': [_b('new', '2026-11-25T10:00:00+00:00')],
        }),
        '/api/routine-skips/new/dismiss' => FakeAdapter.json({
          'skip': {'id': 'new', 'state': 'dismissed'},
        }),
        _ => FakeAdapter.json([]),
      },
    );
    final container = ProviderContainer(
      overrides: [
        sessionStoreProvider.overrideWithValue(
          MemorySessionStore()
            ..url = 'http://127.0.0.1:18800'
            ..token = 'tok',
        ),
        httpAdapterProvider.overrideWithValue(adapter),
        liveProvider.overrideWith(_Bots.new),
      ],
    );
    addTearDown(container.dispose);
    await tester.pumpWidget(
      UncontrolledProviderScope(
        container: container,
        child: MaterialApp.router(
          routerConfig: GoRouter(
            routes: [
              GoRoute(
                path: '/',
                builder: (_, _) => const Scaffold(
                  body: SingleChildScrollView(child: MyTurn()),
                ),
              ),
            ],
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Recently blocked'), findsOneWidget);
    expect(
      find.text('Gela skipped: Delete a task · Morning news'),
      findsOneWidget,
    );
    expect(find.text('dup'), findsNothing);
    expect(find.text('Always for this routine'), findsOneWidget);
    await tester.tap(find.text('Dismiss'));
    await tester.pumpAndSettle();
    expect(
      adapter.requests.any((r) => r.path == '/api/routine-skips/new/dismiss'),
      isTrue,
    );
  });

  test('a blocked row carries its rows and can_do to the chips', () {
    final rows = [
      {'key': 'draft', 'label': 'Message', 'value': 'Hi', 'truncated': false},
    ];
    final row = parseBlocked({
      'blocked': [
        {..._b('a', '2026-11-25T10:00:00+00:00'), 'rows': rows, 'can_do': false},
      ],
    }, {'g': 'Gela'}).single;
    expect(row.skip['rows'], rows);
    expect(row.skip['can_do'], isFalse);
    final older = parseBlocked({'blocked': [_b('b', '2026-11-25T10:00:00+00:00')]}, {'g': 'Gela'}).single;
    expect(older.skip['can_do'], isTrue);                 // an older server: Do it stays
  });

  test('without blocked, the older routine_skip rows stay and the web mark shows',
      () {
    final rows = parseMyTurn({
      'rows': [
        {'kind': 'routine_skip', 'id': 's', 'bot_id': 'g', 'text': 'Gela skipped: x'}
      ]
    }, {'g': 'Gela'});
    expect(rows, hasLength(1));
    expect(parseBlocked({'blocked': [_b('a', '2026-11-25T10:00:00+00:00')]},
            {'g': 'Gela'}).single.tainted,
        isTrue);
  });
}
