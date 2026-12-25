import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/providers.dart';
import 'package:roost_mobile/api/session_store.dart';
import 'package:roost_mobile/privacy/hidden_sheet.dart';

import '../fake_adapter.dart';

const _rows = [
  {'placeholder': '⟦person 1⟧', 'kind': 'person', 'value': 'María López', 'listed': false},
  {'placeholder': '⟦business 1⟧', 'kind': 'business', 'value': 'Acme SL', 'listed': true},
  {'placeholder': '⟦address 1⟧', 'kind': 'address', 'value': 'Calle Mayor 1', 'listed': false},
];

Future<FakeAdapter> _pump(WidgetTester tester, FakeHandler handler) async {
  final adapter = FakeAdapter(handler);
  final container = ProviderContainer(overrides: [
    sessionStoreProvider.overrideWithValue(MemorySessionStore()),
    httpAdapterProvider.overrideWithValue(adapter),
  ]);
  addTearDown(container.dispose);
  await tester.pumpWidget(UncontrolledProviderScope(
    container: container,
    child: const MaterialApp(home: Scaffold(body: HiddenSheet(threadId: 't 1'))),
  ));
  await tester.pumpAndSettle();
  return adapter;
}

void main() {
  testWidgets('lists placeholder → value; Always hide only on unlisted person or business',
      (tester) async {
    final adapter = await _pump(tester, (o) => FakeAdapter.json(_rows));
    expect(adapter.requests.first.path, '/api/threads/t%201/hidden');
    expect(find.text('⟦person 1⟧ → María López'), findsOneWidget);
    expect(find.text('⟦business 1⟧ → Acme SL'), findsOneWidget);
    expect(find.text('⟦address 1⟧ → Calle Mayor 1'), findsOneWidget);
    expect(find.text('Always hide'), findsOneWidget);
  });

  testWidgets('Always hide adds the name and the row becomes listed', (tester) async {
    final adapter = await _pump(tester, (o) {
      if (o.method == 'POST') {
        return FakeAdapter.json(
            {'id': 'n1', 'kind': 'person', 'name': 'María López', 'variants': <String>[]},
            status: 201);
      }
      return FakeAdapter.json(_rows);
    });
    await tester.tap(find.text('Always hide'));
    await tester.pumpAndSettle();
    final post = adapter.requests.firstWhere((r) => r.method == 'POST');
    expect(post.path, '/api/privacy/names');
    expect(post.data, {'kind': 'person', 'name': 'María López', 'variants': <String>[]});
    expect(find.text('Always hide'), findsNothing);
  });

  testWidgets('an empty chat says nothing was hidden', (tester) async {
    await _pump(tester, (o) => FakeAdapter.json(<Object>[]));
    expect(find.text('Nothing was hidden in this chat.'), findsOneWidget);
  });

  testWidgets('a failed Always hide shows the error and keeps the button', (tester) async {
    await _pump(tester, (o) {
      if (o.method == 'POST') return FakeAdapter.json({'detail': 'Too many names.'}, status: 422);
      return FakeAdapter.json(_rows);
    });
    await tester.tap(find.text('Always hide'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Too many names.'), findsOneWidget);
    expect(find.text('Always hide'), findsOneWidget);
  });
}
