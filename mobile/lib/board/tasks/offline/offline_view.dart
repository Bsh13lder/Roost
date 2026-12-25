import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:timezone/timezone.dart' as tz;

import '../../../util/app_time.dart';
import '../task_dates.dart';
import '../task_models.dart';
import 'offline_queue.dart';
import 'offline_store.dart';

// What the offline screens show: the kept copy with every waiting change
// played over it, in order. The kept copy itself is never changed; after a
// sync the server's list replaces it (O8).

/// The tasks as the offline screens show them.
@immutable
class OfflineView {
  const OfflineView({required this.waiting, required this.kept});

  /// Tasks added offline, still waiting to sync (their raw line is their
  /// title until an edit changes it).
  final List<TaskItem> waiting;

  /// The kept open list with the waiting changes on it.
  final List<TaskItem> kept;

  /// Any task on screen by its id (real or client).
  TaskItem? byId(String id) {
    for (final t in [...waiting, ...kept]) {
      if (t.id == id) return t;
    }
    return null;
  }
}

/// What the offline screens draw, recomputed whenever a change is kept.
final offlineViewProvider = Provider<AsyncValue<OfflineView>>(
    (ref) => ref.watch(offlineTasksProvider).whenData((t) => viewOf(t)));

/// The kept copy with [t]'s queue played over it. [today] is the account's
/// day; a task's day group is reckoned from its due day against it.
OfflineView viewOf(OfflineTasks t, {DateTime? today}) {
  final day = today ?? appToday();
  final waitingIds = {for (final a in t.waitingAdds) a.clientId};
  var tasks = <TaskItem>[
    for (final a in t.waitingAdds)
      TaskItem(id: a.clientId, title: a.text, status: 'todo', priority: 'medium'),
    for (final k in t.kept) _fresh(k, day),
  ];
  for (final change in t.queue) {
    tasks = _apply(tasks, change, day);
  }
  return OfflineView(
    waiting: List.unmodifiable(
        [for (final x in tasks) if (waitingIds.contains(x.id)) x]),
    kept: List.unmodifiable(
        [for (final x in tasks) if (!waitingIds.contains(x.id)) x]),
  );
}

List<TaskItem> _apply(List<TaskItem> tasks, QueuedChange c, DateTime day) {
  if (c is QueuedDelete) return [for (final x in tasks) if (x.id != c.taskId) x];
  final id = c.taskId;
  if (id == null) return tasks;
  return [for (final x in tasks) x.id == id ? _changed(x, c, day) : x];
}

TaskItem _patched(TaskItem t, Map<String, dynamic> wire) =>
    TaskItem.fromJson({...t.toJson(), ...wire});

TaskItem _changed(TaskItem t, QueuedChange c, DateTime day) => switch (c) {
      QueuedDone() => t.withStatus('done'),
      QueuedEdit() => _edited(t, c.fields, day),
      QueuedStepAdd() => _withSteps(t, [
          ...t.steps,
          TaskStep(id: c.stepId, title: c.title, done: false),
        ]),
      QueuedStepEdit() => _withSteps(t, [
          for (final s in t.steps)
            s.id == c.stepId
                ? TaskStep(
                    id: s.id,
                    title: c.fields['title'] as String? ?? s.title,
                    done: c.fields['done'] as bool? ?? s.done,
                  )
                : s,
        ]),
      QueuedStepDelete() =>
        _withSteps(t, [for (final s in t.steps) if (s.id != c.stepId) s]),
      _ => t,
    };

TaskItem _withSteps(TaskItem t, List<TaskStep> steps) =>
    _patched(t, {'steps': [for (final s in steps) s.toJson()]});

TaskItem _edited(TaskItem t, Map<String, Object?> fields, DateTime day) {
  final wire = <String, dynamic>{
    for (final e in fields.entries)
      if (e.key != 'due_date') e.key: e.value,
  };
  if (fields.containsKey('due_date')) {
    final due = shownDue(fields['due_date'] as String?);
    wire['due_date'] = due;
    wire['due_bucket'] = dueBucketOf(due, day);
  }
  return _patched(t, wire);
}

/// A kept task's day group reckoned again for [day]: a list kept days ago
/// still puts yesterday's task under Overdue. One with no due day keeps the
/// server's group.
TaskItem _fresh(TaskItem t, DateTime day) => t.dueDate == null
    ? t
    : _patched(t, {'due_bucket': dueBucketOf(t.dueDate, day)});

/// The server's `due_bucket` words for [due] against the account's [day].
String dueBucketOf(String? due, DateTime day) {
  final r = readDue(due);
  if (r == null) return 'none';
  final ahead = r.day.difference(DateTime.utc(day.year, day.month, day.day)).inDays;
  if (ahead < 0) return 'overdue';
  if (ahead == 0) return 'today';
  if (ahead == 1) return 'tomorrow';
  return ahead < DateTime.daysPerWeek ? 'week' : 'later';
}

/// The due a waiting edit shows: the day as is, a day and clock ("…T09:30",
/// the account's clock, as the server reads it) as a moment with its offset.
String? shownDue(String? wire) {
  if (wire == null || wire.length < 10) return null;
  if (!wire.contains('T')) return wire;
  final at = DateTime.tryParse(wire);
  if (at == null) return wire.substring(0, 10);
  return tz.TZDateTime(appLocation(), at.year, at.month, at.day, at.hour,
          at.minute)
      .toIso8601String();
}
