import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/providers.dart';
import 'package:roost_mobile/api/session_store.dart';
import 'package:roost_mobile/privacy/privacy_group.dart';
import 'package:roost_mobile/privacy/privacy_models.dart';
import 'package:roost_mobile/privacy/private_names_screen.dart';

import '../fake_adapter.dart';

const _maria = {
  'id': 'n1',
  'kind': 'person',
  'name': 'María López',
  'variants': ['Mari'],
};

Future<FakeAdapter> _pump(
  WidgetTester tester,
  FakeHandler handler,
  Widget home, {
  bool suggestions = false,
}) async {
  final adapter = FakeAdapter(
    (o) =>
        !suggestions && o.path.endsWith('/suggestions') ? FakeAdapter.json(<Object>[]) : handler(o),
  );
  final container = ProviderContainer(
    overrides: [
      sessionStoreProvider.overrideWithValue(MemorySessionStore()),
      httpAdapterProvider.overrideWithValue(adapter),
    ],
  );
  addTearDown(container.dispose);
  await tester.pumpWidget(
    UncontrolledProviderScope(
      container: container,
      child: MaterialApp(home: home),
    ),
  );
  await tester.pumpAndSettle();
  return adapter;
}

Iterable<Object?> _sent(FakeAdapter a, String method) =>
    a.requests.where((r) => r.method == method).map((r) => r.data);

void main() {
  testWidgets('a failed Don\'t hide keeps the row; a 404 removes it', (tester) async {
    var code = 500;
    final adapter = await _pump(
      tester,
      (o) {
        if (o.path.endsWith('/s1/dismiss')) {
          return FakeAdapter.json({'detail': 'That suggestion is gone.'}, status: code);
        }
        if (o.path.endsWith('/suggestions')) {
          return FakeAdapter.json(
            code == 404
                ? <Object>[]
                : [
                    {'id': 's1', 'name': 'Carlos Ruiz', 'seen': 1},
                  ],
          );
        }
        return FakeAdapter.json(<Object>[]);
      },
      const PrivateNamesScreen(),
      suggestions: true,
    );
    await tester.tap(find.byKey(const Key('suggest-dismiss-s1')));
    await tester.pumpAndSettle();
    expect(find.text('Carlos Ruiz'), findsOneWidget);
    expect(find.byType(SnackBar), findsOneWidget);
    code = 404;
    await tester.tap(find.byKey(const Key('suggest-dismiss-s1')));
    await tester.pumpAndSettle();
    expect(find.text('Carlos Ruiz'), findsNothing);
    expect(adapter.requests.where((r) => r.path.endsWith('/s1/dismiss')), hasLength(2));
  });

  testWidgets('suggestions: Hide posts the note, Don\'t hide posts dismiss', (tester) async {
    var rows = [
      {'id': 's1', 'name': 'Carlos Ruiz', 'seen': 3},
      {'id': 's2', 'name': 'Ana Pons', 'seen': 1},
    ];
    final adapter = await _pump(
      tester,
      (o) {
        if (o.path.endsWith('/s1/hide')) {
          rows = [rows[1]];
          return FakeAdapter.json({..._maria, 'name': 'Carlos Ruiz', 'note': 'my lawyer'});
        }
        if (o.path.endsWith('/s2/dismiss')) {
          rows = [];
          return FakeAdapter.json(<String, dynamic>{}, status: 204);
        }
        if (o.path.endsWith('/suggestions')) return FakeAdapter.json(rows);
        return FakeAdapter.json(<Object>[]);
      },
      const PrivateNamesScreen(),
      suggestions: true,
    );
    expect(find.text('Found in your chats'), findsOneWidget);
    expect(find.text('seen 3 times'), findsOneWidget);
    expect(find.text('seen 1 times'), findsNothing);
    await tester.tap(find.byKey(const Key('suggest-hide-s1')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('suggest-note')), 'my lawyer');
    await tester.tap(find.byKey(const Key('suggest-hide-confirm')));
    await tester.pumpAndSettle();
    expect(_sent(adapter, 'POST'), [
      {'note': 'my lawyer'},
    ]);
    expect(find.text('Carlos Ruiz'), findsNothing);
    await tester.tap(find.byKey(const Key('suggest-dismiss-s2')));
    await tester.pumpAndSettle();
    expect(adapter.requests.any((r) => r.path.endsWith('/s2/dismiss')), isTrue);
    expect(find.text('Ana Pons'), findsNothing);
    expect(find.text('Found in your chats'), findsNothing);
  });

  test('parseVariants splits on commas and drops blanks', () {
    expect(parseVariants(' Mari, ,Maruja ,'), ['Mari', 'Maruja']);
    expect(parseVariants(''), isEmpty);
  });

  testWidgets('the list shows each name with its kind and spellings', (tester) async {
    await _pump(tester, (o) => FakeAdapter.json([_maria]), const PrivateNamesScreen());
    expect(find.text('María López'), findsOneWidget);
    expect(find.text('Person · Mari'), findsOneWidget);
    expect(find.textContaining('Capital letters and accents do not matter'), findsOneWidget);
  });

  testWidgets('an empty list says so', (tester) async {
    await _pump(tester, (o) => FakeAdapter.json(<Object>[]), const PrivateNamesScreen());
    expect(find.text('No private names yet.'), findsOneWidget);
  });

  testWidgets('Add posts kind, name and comma-separated spellings, then lists it', (tester) async {
    var saved = false;
    final adapter = await _pump(tester, (o) {
      if (o.method == 'POST') {
        saved = true;
        return FakeAdapter.json(_maria, status: 201);
      }
      return FakeAdapter.json(saved ? [_maria] : <Object>[]);
    }, const PrivateNamesScreen());
    await tester.tap(find.byKey(const Key('names-add')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('name-kind')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Business').last);
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('name-name')), ' María López ');
    await tester.enterText(find.byKey(const Key('name-variants')), 'Mari, Maruja');
    await tester.pump();
    await tester.tap(find.byKey(const Key('name-save')));
    await tester.pumpAndSettle();
    expect(_sent(adapter, 'POST'), [
      {
        'kind': 'business',
        'name': 'María López',
        'variants': ['Mari', 'Maruja'],
      },
    ]);
    expect(find.text('María López'), findsOneWidget);
    expect(find.byKey(const Key('name-save')), findsNothing);
  });

  testWidgets("a refusal (409) shows the server's words and keeps the sheet", (tester) async {
    await _pump(tester, (o) {
      if (o.method == 'POST') {
        return FakeAdapter.json({'detail': 'That name is already on your list.'}, status: 409);
      }
      return FakeAdapter.json(<Object>[]);
    }, const PrivateNamesScreen());
    await tester.tap(find.byKey(const Key('names-add')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('name-name')), 'María');
    await tester.pump();
    await tester.tap(find.byKey(const Key('name-save')));
    await tester.pumpAndSettle();
    expect(find.textContaining('already on your list'), findsOneWidget);
    expect(find.byKey(const Key('name-save')), findsOneWidget);
  });

  testWidgets('Save waits for a name', (tester) async {
    final adapter = await _pump(
      tester,
      (o) => FakeAdapter.json(<Object>[]),
      const PrivateNamesScreen(),
    );
    await tester.tap(find.byKey(const Key('names-add')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('name-save')));
    await tester.pumpAndSettle();
    expect(_sent(adapter, 'POST'), isEmpty);
  });

  testWidgets('Edit PATCHes and the row updates', (tester) async {
    var edited = false;
    final adapter = await _pump(tester, (o) {
      if (o.method == 'PATCH') {
        expect(o.path, '/api/privacy/names/n1');
        edited = true;
        return FakeAdapter.json({..._maria, 'name': 'María Gil'});
      }
      return FakeAdapter.json([
        edited ? {..._maria, 'name': 'María Gil'} : _maria,
      ]);
    }, const PrivateNamesScreen());
    await tester.tap(find.byKey(const Key('name-edit-n1')));
    await tester.pumpAndSettle();
    expect(find.text('Edit a name'), findsOneWidget);
    await tester.enterText(find.byKey(const Key('name-name')), 'María Gil');
    await tester.pump();
    await tester.tap(find.byKey(const Key('name-save')));
    await tester.pumpAndSettle();
    expect(_sent(adapter, 'PATCH'), [
      {
        'kind': 'person',
        'name': 'María Gil',
        'variants': ['Mari'],
        'note': '',
      },
    ]);
    expect(find.text('María Gil'), findsOneWidget);
  });

  testWidgets('Delete asks first, then deletes', (tester) async {
    var gone = false;
    final adapter = await _pump(tester, (o) {
      if (o.method == 'DELETE') {
        gone = true;
        return FakeAdapter.json(null, status: 204);
      }
      return FakeAdapter.json(gone ? <Object>[] : [_maria]);
    }, const PrivateNamesScreen());
    await tester.tap(find.byKey(const Key('name-delete-n1')));
    await tester.pumpAndSettle();
    expect(find.text('Stop hiding María López? It will go to the AI as written.'), findsOneWidget);
    await tester.tap(find.text('Delete').last);
    await tester.pumpAndSettle();
    expect(
      adapter.requests.where((r) => r.method == 'DELETE').single.path,
      '/api/privacy/names/n1',
    );
    expect(find.text('María López'), findsNothing);
  });

  testWidgets('cancelling the question deletes nothing', (tester) async {
    final adapter = await _pump(
      tester,
      (o) => FakeAdapter.json([_maria]),
      const PrivateNamesScreen(),
    );
    await tester.tap(find.byKey(const Key('name-delete-n1')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    expect(adapter.requests.where((r) => r.method == 'DELETE'), isEmpty);
  });

  group('the Privacy card', () {
    var model = 'missing';
    var findNames = false;
    FakeReply handler(o) {
      if (o.path == '/api/privacy/names') return FakeAdapter.json([_maria]);
      if (o.method == 'PUT') {
        findNames = (o.data as Map)['find_names'] == true;
        model = findNames ? 'downloading' : 'missing';
      }
      return FakeAdapter.json({'find_names': findNames, 'model': model});
    }

    setUp(() {
      model = 'missing';
      findNames = false;
    });

    testWidgets('shows the count; the switch downloads, polls every 3 s, then Ready', (
      tester,
    ) async {
      final adapter = await _pump(
        tester,
        handler,
        const Scaffold(body: SingleChildScrollView(child: PrivacyGroup())),
      );
      expect(find.text('1 name'), findsOneWidget);
      await tester.tap(find.byKey(const Key('privacy-find-names')));
      await tester.pumpAndSettle();
      expect(_sent(adapter, 'PUT'), [
        {'find_names': true},
      ]);
      expect(find.text('Downloading…'), findsOneWidget);
      model = 'ready';
      await tester.pump(const Duration(seconds: 3));
      await tester.pumpAndSettle();
      expect(find.text('Ready'), findsOneWidget);
      final gets = adapter.requests.length;
      await tester.pump(const Duration(seconds: 6));
      expect(adapter.requests.length, gets, reason: 'polling stops once ready');
    });

    testWidgets('a switch error shows under the row', (tester) async {
      await _pump(tester, (o) {
        if (o.method == 'PUT') return FakeAdapter.json({'detail': 'Not now.'}, status: 409);
        return handler(o);
      }, const Scaffold(body: SingleChildScrollView(child: PrivacyGroup())));
      await tester.tap(find.byKey(const Key('privacy-find-names')));
      await tester.pumpAndSettle();
      expect(find.textContaining('Not now.'), findsOneWidget);
    });
  });
}
