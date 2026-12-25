import 'dart:convert';

import 'package:dio/dio.dart' show RequestOptions;
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/reachability.dart';
import 'package:roost_mobile/api/session_store.dart';
import 'package:roost_mobile/board/money/offline_money_screen.dart';
import 'package:roost_mobile/board/tasks/offline/offline_agenda.dart';
import 'package:roost_mobile/board/tasks/offline/offline_agenda_screen.dart';
import 'package:roost_mobile/board/tasks/offline/offline_task_page.dart';
import 'package:roost_mobile/board/tasks/task_dates.dart';
import 'package:roost_mobile/board/tasks/task_models.dart';
import 'package:roost_mobile/util/app_time.dart';

import '../../fake_adapter.dart';
import '../../offline_test.dart' show homeAnswer, pumpApp;

// Offline 2 (docs/plans/2026-11-08-roost-offline-tasks.md): editing tasks,
// the agenda and money with no connection.

String _day(int ahead) => isoDay(appToday().add(Duration(days: ahead)));

Map<String, Object?> _task(String id, String title,
        {String? due, List<Map<String, Object?>> steps = const []}) =>
    {
      'id': id,
      'title': title,
      'status': 'todo',
      'priority': 'medium',
      'due_date': due,
      'steps': steps,
    };

Map<String, Object?> _money() => {
      'from': '2026-09-17',
      'to': '2026-11-15',
      'currency': 'EUR',
      'expenses': [
        {
          'id': 'e1',
          'amount': '12.50',
          'currency': 'EUR',
          'description': 'Lunch',
          'project': 'General',
          'spent_at': '2026-11-14',
          'kind': 'expense',
          'status': 'posted',
        },
      ],
      'days': [
        {'day': '2026-11-14', 'count': 1, 'totals': {'EUR': '12.50'}, 'bar_percent': 100},
      ],
      'summary': {'count': 1, 'totals': {'EUR': '12.50'}},
    };

MemorySessionStore _store({bool money = false}) => MemorySessionStore()
  ..url = 'http://127.0.0.1:18800'
  ..token = 'tok'
  ..offlineTasks = jsonEncode({
    'kept': [
      _task('t1', 'Pay rent', due: '${_day(0)}T09:30:00+00:00', steps: [
        {'id': 's1', 'title': 'Bank', 'done': false},
      ]),
      _task('t2', 'File taxes', due: _day(-2)),
      _task('t3', 'Someday thing'),
    ],
    'queue': <Object>[],
    'notes': <Object>[],
    if (money) 'money': _money(),
    if (money) 'money_at': '2026-11-15T10:00:00+00:00',
  });

FakeReply _answer(RequestOptions o) {
  if (o.method == 'POST' && o.uri.path == '/api/money/offline') {
    return FakeAdapter.json({'id': 'e9', 'created': true}, status: 201);
  }
  if (o.method == 'GET' && o.uri.path == '/api/money/range') {
    return FakeAdapter.json(_money());
  }
  if (o.uri.path.startsWith('/api/tasks/')) return FakeAdapter.json(_task('t', 't'));
  return homeAnswer(o);
}

List<Map<String, dynamic>> _queue(MemorySessionStore s) => [
      for (final q in (jsonDecode(s.offlineTasks!) as Map)['queue'] as List)
        (q as Map).cast<String, dynamic>(),
    ];

Future<void> _open(WidgetTester tester, String key) async {
  await tester.tap(find.byKey(Key(key)));
  await tester.pumpAndSettle();
}

void main() {
  setUp(() => setAppZone('UTC'));

  testWidgets('the offline screen lists Tasks, Calendar and Money, and says '
      'what needs the Mac', (tester) async {
    await pumpApp(tester, SwitchAdapter(_answer, down: true), store: _store());
    for (final k in ['offline-open-tasks', 'offline-open-calendar', 'offline-open-money']) {
      expect(find.byKey(Key(k)), findsOneWidget);
    }
    expect(find.text('Chat, bots, notes and documents need your Mac.'),
        findsOneWidget);
  });

  testWidgets('a kept task is edited offline: only what changed is queued',
      (tester) async {
    final store = _store();
    await pumpApp(tester, SwitchAdapter(_answer, down: true), store: store);
    await _open(tester, 'offline-open-tasks');
    await _open(tester, 'offline-open-t1');
    expect(find.byType(OfflineTaskPage), findsOneWidget);

    await tester.enterText(find.byKey(const Key('offline-task-title')), 'Pay the rent');
    await tester.tap(find.byKey(const Key('offline-priority-high')));
    await tester.pump();
    await tester.ensureVisible(find.byKey(const Key('offline-task-save')));
    await _open(tester, 'offline-task-save');

    expect(_queue(store).single['fields'],
        {'title': 'Pay the rent', 'priority': 'high'});
    expect(find.text('Pay the rent'), findsOneWidget);
  });

  testWidgets('the due changes at once, and can be cleared', (tester) async {
    final store = _store();
    await pumpApp(tester, SwitchAdapter(_answer, down: true), store: store);
    await _open(tester, 'offline-open-tasks');
    await _open(tester, 'offline-open-t2');
    await _open(tester, 'offline-task-due');
    await _open(tester, 'pick-Tomorrow');
    expect(_queue(store).single['fields'], {'due_date': _day(1)});
    expect(find.text('Tomorrow'), findsWidgets);

    await _open(tester, 'offline-task-due');
    await _open(tester, 'pick-No date');
    expect(_queue(store).single['fields'], {'due_date': null});
    expect(find.text('No date'), findsOneWidget);
  });

  testWidgets('steps are added, ticked, renamed and deleted offline',
      (tester) async {
    final store = _store();
    await pumpApp(tester, SwitchAdapter(_answer, down: true), store: store);
    await _open(tester, 'offline-open-tasks');
    await _open(tester, 'offline-open-t1');

    await tester.tap(find.byKey(const Key('offline-step-check-s1')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Bank'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('offline-step-rename')), 'Bank app');
    await _open(tester, 'offline-step-save');
    await tester.enterText(find.byKey(const Key('offline-step-field')), 'Receipt');
    await _open(tester, 'offline-step-add');
    expect(find.text('Receipt'), findsOneWidget);
    expect(find.text('Bank app'), findsOneWidget);

    final added = _queue(store).last;
    await tester.tap(find.byKey(Key('offline-step-delete-${added['step_id']}')));
    await tester.pumpAndSettle();
    expect(find.text('Receipt'), findsNothing);
    final kinds = [for (final q in _queue(store)) q['kind']];
    expect(kinds, ['step_edit']);
    expect(_queue(store).single['fields'], {'done': true, 'title': 'Bank app'});
  });

  testWidgets('a task is deleted offline after a confirm', (tester) async {
    final store = _store();
    await pumpApp(tester, SwitchAdapter(_answer, down: true), store: store);
    await _open(tester, 'offline-open-tasks');
    await _open(tester, 'offline-open-t3');
    await _open(tester, 'offline-task-delete');
    await _open(tester, 'confirm-delete');
    expect(find.text('Someday thing'), findsNothing);
    expect(_queue(store).single['kind'], 'delete');
  });

  testWidgets('a tick waiting to sync can be taken back', (tester) async {
    final store = _store();
    await pumpApp(tester, SwitchAdapter(_answer, down: true), store: store);
    await _open(tester, 'offline-open-tasks');
    await _open(tester, 'offline-check-t3');
    expect(_queue(store), hasLength(1));
    await _open(tester, 'offline-check-t3');
    expect(_queue(store), isEmpty);
  });

  testWidgets('the calendar groups by day with the times', (tester) async {
    await pumpApp(tester, SwitchAdapter(_answer, down: true), store: _store());
    await _open(tester, 'offline-open-calendar');
    expect(find.byType(OfflineAgendaScreen), findsOneWidget);
    expect(find.text('Overdue'), findsOneWidget);
    expect(find.textContaining('Today · '), findsOneWidget);
    expect(find.text('09:30'), findsOneWidget);
    expect(find.text('No date'), findsOneWidget);
    expect(find.textContaining('Times are UTC time'), findsOneWidget);
  });

  testWidgets('money shows the kept list as of its time, and an expense '
      'added offline waits, then syncs', (tester) async {
    final store = _store(money: true);
    final adapter = SwitchAdapter(_answer, down: true);
    await pumpApp(tester, adapter, store: store);
    await _open(tester, 'offline-open-money');
    expect(find.byType(OfflineMoneyScreen), findsOneWidget);
    expect(find.text('As of Sun 15 Nov, 10:00'), findsOneWidget);
    expect(find.text('Lunch'), findsOneWidget);
    expect(find.textContaining('1 expense · €12.50'), findsOneWidget);

    await tester.enterText(
        find.byKey(const Key('offline-expense-field')), '€3 coffee');
    await _open(tester, 'offline-expense');
    expect(find.byKey(const Key('offline-money-waiting')), findsOneWidget);
    expect(find.text('€3 coffee'), findsOneWidget);
    expect(_queue(store).single['kind'], 'expense');

    adapter.down = false;
    await tester.pump(offlineRetryInterval);
    await tester.pumpAndSettle();
    expect(adapter.requests.map((r) => '${r.method} ${r.uri.path}'),
        contains('POST /api/money/offline'));
    expect(_queue(store), isEmpty);
    expect(find.byKey(const Key('offline-money-waiting')), findsNothing);
  });

  testWidgets('with no money kept it says how to fill it', (tester) async {
    await pumpApp(tester, SwitchAdapter(_answer, down: true), store: _store());
    await _open(tester, 'offline-open-money');
    expect(find.byKey(const Key('offline-money-empty')), findsOneWidget);
  });

  test('agenda: overdue first, days in order, untimed first, then No date', () {
    final today = DateTime.utc(2026, 11, 15);
    TaskItem t(String id, String? due) =>
        TaskItem(id: id, title: id, status: 'todo', priority: 'medium', dueDate: due);
    final days = agendaOf([
      t('none', null),
      t('late', '2026-11-13'),
      t('tue-9', '2026-11-17T09:00:00+00:00'),
      t('today-14', '2026-11-15T14:00:00+00:00'),
      t('today-all', '2026-11-15'),
      t('tomorrow', '2026-11-16'),
    ], today);
    expect([for (final d in days) d.title], [
      'Overdue',
      'Today · Sun 15 Nov',
      'Tomorrow · Mon 16 Nov',
      'Tue 17 Nov',
      'No date',
    ]);
    expect([for (final x in days[1].tasks) x.id], ['today-all', 'today-14']);
    expect(agendaDetail(days[1].tasks.first, today), agendaAllDay);
    expect(agendaDetail(days[1].tasks.last, today), '14:00');
    expect(agendaDetail(days[0].tasks.single, today), 'Fri 13 Nov');
    expect(agendaDetail(days.last.tasks.single, today), '');
  });

  test('money as of words', () {
    expect(moneyAsOf(null), '');
  });
}
