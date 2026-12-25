import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/board/tasks/offline/offline_queue.dart';
import 'package:roost_mobile/board/tasks/offline/offline_view.dart';
import 'package:roost_mobile/board/tasks/task_dates.dart';
import 'package:roost_mobile/board/tasks/task_models.dart';
import 'package:roost_mobile/util/app_time.dart';

// Offline 2 (docs/plans/2026-11-08-roost-offline-tasks.md): how changes made
// offline fold together, and how the kept copy shows them.

final _today = DateTime.utc(2026, 11, 15);

TaskItem _task(String id, String title,
        {String? due, List<TaskStep> steps = const []}) =>
    TaskItem(
        id: id,
        title: title,
        status: 'todo',
        priority: 'medium',
        dueDate: due,
        steps: steps);

OfflineTasks _kept(List<TaskItem> tasks) => OfflineTasks.empty.withKept(tasks);

const _add = QueuedAdd(clientId: 'c1', text: 'milk tomorrow', typedAt: 'x');

void main() {
  setUp(() => setAppZone('Europe/Madrid'));
  tearDown(() => setAppZone('UTC'));

  group('folding', () {
    test('edits on one task merge; the newest value of a field wins', () {
      final t = _kept([_task('t1', 'Rent')])
          .edit('t1', 'Rent', {'title': 'Pay rent', 'priority': 'high'})
          .tick('t2')
          .edit('t1', 'Pay rent', {'priority': 'low', 'due_date': null});
      expect(t.queue, hasLength(2));
      final edit = t.queue.first as QueuedEdit;
      expect(edit.fields,
          {'title': 'Pay rent', 'priority': 'low', 'due_date': null});
    });

    test('an edit with nothing changed queues nothing', () {
      expect(_kept([]).edit('t1', 'x', const {}).queue, isEmpty);
    });

    test('untick takes back a waiting tick and sends nothing', () {
      final t = _kept([]).tick('t1', title: 'Rent').untick('t1');
      expect(t.queue, isEmpty);
    });

    test('a tick is queued once', () {
      expect(_kept([]).tick('t1').tick('t1').queue, hasLength(1));
    });

    test('deleting a task added offline drops it and its changes', () {
      final t = _kept([])
          .withChange(_add)
          .edit('c1', 'milk tomorrow', {'priority': 'high'})
          .addStep('c1', 's-1', 'Go to shop')
          .tick('c1')
          .tick('t9')
          .delete('c1', 'milk tomorrow');
      expect(t.queue.single, isA<QueuedDone>());
      expect((t.queue.single as QueuedDone).taskId, 't9');
    });

    test('deleting a kept task drops its waiting changes, then deletes it', () {
      final t = _kept([_task('t1', 'Rent')])
          .edit('t1', 'Rent', {'title': 'x'})
          .tick('t1')
          .delete('t1', 'Rent');
      expect(t.queue.single, isA<QueuedDelete>());
    });

    test('a step added offline and deleted folds away', () {
      final t = _kept([_task('t1', 'Trip')])
          .addStep('t1', 's-1', 'Book')
          .editStep('t1', 's-1', 'Book', {'done': true})
          .deleteStep('t1', 's-1', 'Book');
      expect(t.queue, isEmpty);
    });

    test('a kept step deleted drops its edits and is deleted', () {
      final t = _kept([_task('t1', 'Trip')])
          .editStep('t1', 's1', 'Book', {'title': 'Book flight'})
          .editStep('t1', 's1', 'Book', {'done': true})
          .deleteStep('t1', 's1', 'Book');
      expect(t.queue.single, isA<QueuedStepDelete>());
    });

    test('step edits merge per field', () {
      final t = _kept([])
          .editStep('t1', 's1', 'Book', {'title': 'A'})
          .editStep('t1', 's1', 'Book', {'title': 'B', 'done': true});
      expect((t.queue.single as QueuedStepEdit).fields,
          {'title': 'B', 'done': true});
    });

    test('a synced add points its waiting changes at the real task', () {
      final t = _kept([])
          .withChange(_add)
          .edit('c1', 'milk', {'priority': 'high'})
          .addStep('c1', 's-1', 'Shop');
      final after = t.synced(t.queue.first, taskId: 'real');
      expect([for (final q in after.queue) q.taskId], ['real', 'real']);
    });

    test('a synced step add points its waiting changes at the real step', () {
      final t = _kept([])
          .addStep('t1', 's-1', 'Shop')
          .editStep('t1', 's-1', 'Shop', {'done': true});
      final after = t.synced(t.queue.first, stepId: 's9');
      expect((after.queue.single as QueuedStepEdit).stepId, 's9');
    });

    test('a refused step add drops its waiting changes with one note', () {
      final t = _kept([])
          .addStep('t1', 's-1', 'Shop')
          .editStep('t1', 's-1', 'Shop', {'done': true});
      final after = t.refused(t.queue.first);
      expect(after.queue, isEmpty);
      expect(after.notes, ["Couldn't sync: Shop"]);
    });

    test('a gone edit is noted once and takes the task\'s other changes', () {
      final t = _kept([])
          .edit('t1', 'Rent', {'title': 'Pay'})
          .addStep('t1', 's-1', 'Bank')
          .tick('t2');
      final after = t.gone(t.queue.first);
      expect(after.notes, ["Couldn't sync: Rent"]);
      expect(after.queue.single, isA<QueuedDone>());
    });

    test('a gone tick, delete or step delete is silent', () {
      for (final head in const <QueuedChange>[
        QueuedDone(taskId: 't1'),
        QueuedDelete(taskId: 't1', title: 'x'),
        QueuedStepDelete(taskId: 't1', stepId: 's1', title: 'y'),
      ]) {
        final after = _kept([]).withChange(head).gone(head);
        expect(after.queue, isEmpty);
        expect(after.notes, isEmpty);
      }
    });

    test('a gone step edit drops only that step\'s changes', () {
      final t = _kept([])
          .editStep('t1', 's1', 'Book', {'done': true})
          .editStep('t1', 's2', 'Pack', {'done': true});
      final after = t.gone(t.queue.first);
      expect((after.queue.single as QueuedStepEdit).stepId, 's2');
      expect(after.notes, ["Couldn't sync: Book"]);
    });

    test('every kind of change and the kept money survive JSON', () {
      final t = _kept([_task('t1', 'Rent')])
          .withChange(_add)
          .tick('t1')
          .edit('t1', 'Rent', {'due_date': '2026-11-16T09:30'})
          .addStep('t1', 's-1', 'A')
          .editStep('t1', 's1', 'B', {'done': true})
          .deleteStep('t1', 's2', 'C')
          .withChange(const QueuedExpense(
              clientId: 'e1', text: '€3 coffee', typedAt: 'y'))
          .delete('t3', 'Old')
          .withMoney({'summary': {'count': 1}}, '2026-11-15T10:00:00+01:00');
      final back = OfflineTasks.fromJson(t.toJson());
      expect(back.toJson(), t.toJson());
      expect(back.queue.map((q) => q.runtimeType).toList(), [
        QueuedAdd, QueuedDone, QueuedEdit, QueuedStepAdd, QueuedStepEdit,
        QueuedStepDelete, QueuedExpense, QueuedDelete,
      ]);
      expect(back.waitingExpenses.single.text, '€3 coffee');
      expect(back.moneyAt, '2026-11-15T10:00:00+01:00');
      expect(OfflineTasks.fromJson({
        'queue': [
          {'kind': 'mystery'},
        ],
      }).queue, isEmpty);
    });
  });

  group('the view', () {
    test('edits, steps, ticks and deletes show at once', () {
      final t = _kept([
        _task('t1', 'Rent', steps: const [
          TaskStep(id: 's1', title: 'Bank', done: false),
          TaskStep(id: 's2', title: 'Old', done: false),
        ]),
        _task('t2', 'Gone'),
        _task('t3', 'Tick me'),
      ])
          .edit('t1', 'Rent',
              {'title': 'Pay rent', 'description': 'by card', 'priority': 'high'})
          .editStep('t1', 's1', 'Bank', {'title': 'Bank app', 'done': true})
          .deleteStep('t1', 's2', 'Old')
          .addStep('t1', 's-1', 'Receipt')
          .delete('t2', 'Gone')
          .tick('t3');
      final v = viewOf(t, today: _today);
      expect(v.kept.map((x) => x.id), ['t1', 't3']);
      final rent = v.byId('t1')!;
      expect((rent.title, rent.description, rent.priority),
          ('Pay rent', 'by card', 'high'));
      expect([for (final s in rent.steps) '${s.title}:${s.done}'],
          ['Bank app:true', 'Receipt:false']);
      expect(v.byId('t3')!.isDone, isTrue);
    });

    test('a due with a time shows on the account\'s clock', () {
      final t = _kept([_task('t1', 'Call')])
          .edit('t1', 'Call', {'due_date': '2026-11-16T09:30'});
      final call = viewOf(t, today: _today).byId('t1')!;
      expect(dueWords(call.dueDate, today: _today), 'Tomorrow 09:30');
      expect(call.dueBucket, 'tomorrow');
    });

    test('clearing the due puts it under No date', () {
      final t = _kept([_task('t1', 'Call', due: '2026-11-10')])
          .edit('t1', 'Call', {'due_date': null});
      final call = viewOf(t, today: _today).byId('t1')!;
      expect((call.dueDate, call.dueBucket), (null, 'none'));
    });

    test('a list kept days ago is grouped by today\'s day', () {
      final t = _kept([_task('t1', 'Old', due: '2026-11-14')]);
      expect(viewOf(t, today: _today).byId('t1')!.dueBucket, 'overdue');
    });

    test('changes on a task added offline show on its waiting row', () {
      final t = _kept([])
          .withChange(_add)
          .edit('c1', 'milk tomorrow', {'title': 'Milk'})
          .addStep('c1', 's-1', 'Oat');
      final v = viewOf(t, today: _today);
      expect(v.kept, isEmpty);
      expect(v.waiting.single.title, 'Milk');
      expect(v.waiting.single.steps.single.title, 'Oat');
    });

    test('day groups', () {
      expect(dueBucketOf(null, _today), 'none');
      expect(dueBucketOf('2026-11-14', _today), 'overdue');
      expect(dueBucketOf('2026-11-15', _today), 'today');
      expect(dueBucketOf('2026-11-16', _today), 'tomorrow');
      expect(dueBucketOf('2026-11-19', _today), 'week');
      expect(dueBucketOf('2026-12-30', _today), 'later');
      expect(shownDue(null), isNull);
      expect(shownDue('2026-11-16'), '2026-11-16');
    });
  });
}
