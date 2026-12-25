import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/providers.dart';
import 'package:roost_mobile/api/session_store.dart';
import 'package:roost_mobile/routines/allowances_list.dart';
import 'package:roost_mobile/routines/routine_editor.dart';

import '../fake_adapter.dart';

void main() {
  testWidgets('the routine editor lists allowances and Remove sends DELETE', (
    tester,
  ) async {
    var rows = [
      {
        'id': 'a1',
        'routine_id': 'r1',
        'words': 'Allowed by you: delete a task',
      },
    ];
    final adapter = FakeAdapter((o) {
      if (o.method == 'DELETE') {
        expect(o.path, '/api/routines/r1/allowances/a1');
        rows = [];
        return FakeAdapter.json(null, status: 204);
      }
      return FakeAdapter.json({'allowances': rows});
    });
    final container = ProviderContainer(
      overrides: [
        sessionStoreProvider.overrideWithValue(
          MemorySessionStore()
            ..url = 'http://127.0.0.1:18800'
            ..token = 'tok',
        ),
        httpAdapterProvider.overrideWithValue(adapter),
      ],
    );
    addTearDown(container.dispose);
    tester.view.physicalSize = const Size(1080, 3000);
    tester.view.devicePixelRatio = 2.5;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      UncontrolledProviderScope(
        container: container,
        child: const MaterialApp(
          home: Scaffold(
            body: RoutineEditor(
              botId: 'g',
              routine: {
                'id': 'r1',
                'name': 'News',
                'instructions': 'x',
                'schedule': {
                  'kind': 'times',
                  'days': [1],
                  'times': ['09:00'],
                },
              },
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Allowed by you: delete a task'), findsOneWidget);
    await tester.ensureVisible(find.text('Remove'));
    await tester.tap(find.text('Remove'));
    await tester.pumpAndSettle();
    expect(adapter.requests.where((r) => r.method == 'DELETE'), hasLength(1));
    expect(find.text('Allowed by you: delete a task'), findsNothing);
  });

  testWidgets('a failed load offers Retry and a later success clears it',
      (tester) async {
    var fail = true;
    final adapter = FakeAdapter((o) => fail
        ? FakeAdapter.json({'detail': 'x'}, status: 500)
        : FakeAdapter.json({
            'allowances': [
              {'id': 'a1', 'routine_id': 'r1', 'words': 'Allowed: x'}
            ]
          }));
    final container = ProviderContainer(overrides: [
      sessionStoreProvider.overrideWithValue(MemorySessionStore()),
      httpAdapterProvider.overrideWithValue(adapter),
    ]);
    addTearDown(container.dispose);
    await tester.pumpWidget(UncontrolledProviderScope(
      container: container,
      child: const MaterialApp(
          home: Scaffold(body: AllowancesList(routineId: 'r1'))),
    ));
    await tester.pumpAndSettle();
    expect(find.text('Retry'), findsOneWidget);
    fail = false;
    await tester.tap(find.text('Retry'));
    await tester.pumpAndSettle();
    expect(find.text('Allowed: x'), findsOneWidget);
    expect(find.text('Retry'), findsNothing);
  });
}
