import 'package:dio/dio.dart' show RequestOptions;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/providers.dart';
import 'package:roost_mobile/api/session_store.dart';
import 'package:roost_mobile/board/money/money_api.dart';
import 'package:roost_mobile/board/tasks/offline/offline_queue.dart';
import 'package:roost_mobile/board/tasks/offline/offline_store.dart';
import 'package:roost_mobile/board/tasks/offline/offline_sync.dart';

import '../../fake_adapter.dart';

// Offline 2 (docs/plans/2026-11-08-roost-offline-tasks.md): edits, steps,
// deletes and expenses made offline sync as the online calls do, oldest
// first, and never with a client-side id.

final _typed = DateTime.utc(2026, 11, 15, 9, 0, 0);

Map<String, Object?> _task(String id, String title,
        {List<Map<String, Object?>> steps = const []}) =>
    {
      'id': id,
      'title': title,
      'status': 'todo',
      'priority': 'medium',
      'steps': steps,
    };

/// Answers every route the sync uses with [status] (by "METHOD path", or
/// "METHOD path text" for one line), else a plain success.
FakeHandler _answer({Map<String, int> status = const {}}) =>
    (RequestOptions o) {
      final key = '${o.method} ${o.uri.path}';
      final text = o.data is Map ? (o.data as Map)['text'] : null;
      final code = status['$key $text'] ?? status[key];
      if (code != null && code >= 400) {
        return FakeAdapter.json({'detail': 'no'}, status: code);
      }
      final path = o.uri.path;
      if (o.method == 'POST' && path == '/api/tasks/offline') {
        final body = (o.data as Map).cast<String, dynamic>();
        return FakeAdapter.json(
            {..._task('real-${body['client_id']}', '${body['text']}'), 'created': true},
            status: 201);
      }
      final steps = RegExp(r'^/api/tasks/([^/]+)/steps$').firstMatch(path);
      if (o.method == 'POST' && steps != null) {
        final title = (o.data as Map)['title'];
        return FakeAdapter.json(_task(steps.group(1)!, 'x', steps: [
          {'id': 'old', 'title': 'Old', 'done': false},
          {'id': 'new-step', 'title': title, 'done': false},
        ]), status: 201);
      }
      if (o.method == 'POST' && path == '/api/money/offline') {
        return FakeAdapter.json({'id': 'e1', 'created': true}, status: 201);
      }
      if (o.method == 'GET' && path == '/api/money/range') {
        return FakeAdapter.json({
          'from': '2026-09-17',
          'to': '2026-11-15',
          'expenses': [],
          'days': [],
          'summary': {'count': 7, 'totals': {'EUR': '42.00'}},
        });
      }
      if (o.method == 'GET' && path == '/api/tasks') return FakeAdapter.json([]);
      return FakeAdapter.json(_task('t', 't'));
    };

ProviderContainer _container(FakeAdapter adapter) {
  final s = MemorySessionStore()
    ..url = 'http://127.0.0.1:18800'
    ..token = 'tok';
  var n = 0;
  final c = ProviderContainer(overrides: [
    sessionStoreProvider.overrideWithValue(s),
    httpAdapterProvider.overrideWithValue(adapter),
    offlineClockProvider.overrideWithValue(() => _typed),
    clientIdProvider.overrideWithValue(() => 'c${++n}'),
  ]);
  addTearDown(c.dispose);
  return c;
}

OfflineTasksController _tasks(ProviderContainer c) =>
    c.read(offlineTasksProvider.notifier);

Future<OfflineTasks> _state(ProviderContainer c) =>
    c.read(offlineTasksProvider.future);

Future<void> _sync(ProviderContainer c) =>
    c.read(offlineSyncProvider.notifier).sync();

/// "METHOD path" of every change sent (reads left out).
List<String> _sent(FakeAdapter a) => [
      for (final r in a.requests)
        if (r.method != 'GET') '${r.method} ${r.uri.path}',
    ];

Object? _body(FakeAdapter a, String key) =>
    a.requests.firstWhere((r) => '${r.method} ${r.uri.path}' == key).data;

void main() {
  test('an edit sends only the fields that changed, merged', () async {
    final a = FakeAdapter(_answer());
    final c = _container(a);
    await _tasks(c).edit('t1', 'Rent', {'title': 'Pay rent'});
    await _tasks(c).edit('t1', 'Pay rent', {'due_date': '2026-11-16T09:30'});
    await _sync(c);
    expect(_sent(a), ['PATCH /api/tasks/t1']);
    expect(_body(a, 'PATCH /api/tasks/t1'),
        {'title': 'Pay rent', 'due_date': '2026-11-16T09:30'});
    expect((await _state(c)).queue, isEmpty);
  });

  test('changes on a task added offline wait for it and use the real id',
      () async {
    final a = FakeAdapter(_answer());
    final c = _container(a);
    await _tasks(c).add('milk');
    await _tasks(c).edit('c1', 'milk', {'priority': 'high'});
    await _tasks(c).addStep('c1', 'Oat milk');
    await _tasks(c).editStep('c1', 'offline-c2', 'Oat milk', {'done': true});
    await _sync(c);
    expect(_sent(a), [
      'POST /api/tasks/offline',
      'PATCH /api/tasks/real-c1',
      'POST /api/tasks/real-c1/steps',
      'PATCH /api/tasks/real-c1/steps/new-step',
    ]);
    for (final r in a.requests) {
      expect(r.uri.path, isNot(contains('offline-c')));
      expect(r.uri.path, isNot(contains('/c1')));
    }
    expect(_body(a, 'PATCH /api/tasks/real-c1/steps/new-step'), {'done': true});
  });

  test('a delete and a step delete are sent; a 404 on them is silent',
      () async {
    final a = FakeAdapter(_answer(status: {
      'DELETE /api/tasks/t1': 404,
      'DELETE /api/tasks/t2/steps/s1': 404,
    }));
    final c = _container(a);
    await _tasks(c).delete('t1', 'Old');
    await _tasks(c).deleteStep('t2', 's1', 'Step');
    await _tasks(c).delete('t3', 'Other');
    await _sync(c);
    expect(_sent(a), [
      'DELETE /api/tasks/t1',
      'DELETE /api/tasks/t2/steps/s1',
      'DELETE /api/tasks/t3',
    ]);
    final after = await _state(c);
    expect(after.queue, isEmpty);
    expect(after.notes, isEmpty);
  });

  test('an edit on a task gone from the Mac is listed once, with its steps',
      () async {
    final a = FakeAdapter(_answer(status: {'PATCH /api/tasks/t1': 404}));
    final c = _container(a);
    await _tasks(c).edit('t1', 'Rent', {'title': 'Pay'});
    await _tasks(c).addStep('t1', 'Bank');
    await _tasks(c).done('t2', title: 'Other');
    await _sync(c);
    expect(_sent(a), ['PATCH /api/tasks/t1', 'POST /api/tasks/t2/complete']);
    final after = await _state(c);
    expect(after.queue, isEmpty);
    expect(after.notes, ["Couldn't sync: Rent"]);
  });

  test('a step rename on a gone step is listed once', () async {
    final a = FakeAdapter(
        _answer(status: {'PATCH /api/tasks/t1/steps/s1': 404}));
    final c = _container(a);
    await _tasks(c).editStep('t1', 's1', 'Book', {'title': 'Book flight'});
    await _sync(c);
    expect((await _state(c)).notes, ["Couldn't sync: Book"]);
  });

  test('a refused edit is dropped with a note and the rest syncs', () async {
    final a = FakeAdapter(_answer(status: {'PATCH /api/tasks/t1': 422}));
    final c = _container(a);
    await _tasks(c).edit('t1', 'Rent', {'due_date': 'nonsense'});
    await _tasks(c).delete('t2', 'Old');
    await _sync(c);
    expect(_sent(a), ['PATCH /api/tasks/t1', 'DELETE /api/tasks/t2']);
    final after = await _state(c);
    expect(after.queue, isEmpty);
    expect(after.notes, ["Couldn't sync: Rent"]);
  });

  test('a server error keeps every edit for the next round', () async {
    final a = FakeAdapter(_answer(status: {'PATCH /api/tasks/t1': 502}));
    final c = _container(a);
    await _tasks(c).edit('t1', 'Rent', {'title': 'Pay'});
    await _tasks(c).delete('t2', 'Old');
    await _sync(c);
    expect(_sent(a), ['PATCH /api/tasks/t1']);
    expect((await _state(c)).queue, hasLength(2));
  });

  test('a network miss keeps every edit', () async {
    final a = SwitchAdapter(_answer(), down: true);
    final c = _container(a);
    await _tasks(c).editStep('t1', 's1', 'Book', {'done': true});
    await _sync(c);
    expect((await _state(c)).queue, hasLength(1));
  });

  test('an untick before sync sends nothing', () async {
    final a = FakeAdapter(_answer());
    final c = _container(a);
    await _tasks(c).done('t1', title: 'Rent');
    await _tasks(c).undone('t1');
    await _sync(c);
    expect(_sent(a), isEmpty);
  });

  test('an expense line syncs with its typed time, then money reloads',
      () async {
    final a = FakeAdapter(_answer());
    final c = _container(a);
    await _tasks(c).addExpense('€12 lunch yesterday');
    expect((await _state(c)).waitingExpenses.single.text, '€12 lunch yesterday');
    await _sync(c);
    expect(_body(a, 'POST /api/money/offline'), {
      'client_id': 'c1',
      'text': '€12 lunch yesterday',
      'typed_at': '2026-11-15T09:00:00+00:00',
    });
    final after = await _state(c);
    expect(after.queue, isEmpty);
    expect((after.money!['summary'] as Map)['count'], 7);
    expect(after.moneyAt, '2026-11-15T09:00:00+00:00');
  });

  test('an expense the server refuses is listed and dropped', () async {
    final a = FakeAdapter(
        _answer(status: {'POST /api/money/offline lunch with Ana': 422}));
    final c = _container(a);
    await _tasks(c).addExpense('lunch with Ana');
    await _tasks(c).addExpense('€3 coffee');
    await _sync(c);
    final after = await _state(c);
    expect(after.queue, isEmpty);
    expect(after.notes, ["Couldn't sync: lunch with Ana"]);
  });

  test('a 404 on an offline add is a refusal, never silent', () async {
    final a = FakeAdapter(_answer(status: {'POST /api/money/offline': 404}));
    final c = _container(a);
    await _tasks(c).addExpense('€3 coffee');
    await _sync(c);
    expect((await _state(c)).notes, ["Couldn't sync: €3 coffee"]);
  });

  test('keepRecentMoney asks for the last 60 days', () async {
    final a = FakeAdapter(_answer());
    final c = _container(a);
    await keepRecentMoney(c.read(moneyApiProvider), _tasks(c));
    final q = a.requests.single.uri.queryParameters;
    final from = DateTime.parse(q['from']!);
    final to = DateTime.parse(q['to']!);
    expect(to.difference(from).inDays, offlineMoneyDays - 1);
    expect((await _state(c)).money, isNotNull);
  });

  test('empty lines queue nothing', () async {
    final c = _container(FakeAdapter(_answer()));
    await _tasks(c).addExpense('   ');
    await _tasks(c).addStep('t1', ' ');
    expect((await _state(c)).queue, isEmpty);
  });
}
