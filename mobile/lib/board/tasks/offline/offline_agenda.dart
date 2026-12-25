import 'package:intl/intl.dart';

import '../../../workspace/tasks/task_sections.dart';
import '../task_dates.dart';
import '../task_models.dart';

// The offline agenda (Offline 2): the kept tasks by day with their times on
// the account's clock. Overdue, Today, Tomorrow, then each later day, then
// No date. A task ticked offline stays in its day, struck through.

const agendaAllDay = 'All day';
const _overdue = 'overdue';
const _none = 'none';

/// The agenda's day groups for [tasks] against the account's [today].
List<TaskSection> agendaOf(List<TaskItem> tasks, DateTime today) {
  final day = DateTime.utc(today.year, today.month, today.day);
  final groups = <String, List<TaskItem>>{};
  for (final t in tasks) {
    (groups[_keyOf(t, day)] ??= []).add(t);
  }
  final keys = groups.keys.toList()..sort(_byRank);
  return [
    for (final k in keys)
      TaskSection(
        key: 'agenda-$k',
        title: _titleOf(k, day),
        tasks: List.unmodifiable(groups[k]!..sort(_byWhen)),
        tone: k == _overdue ? SectionTone.late : SectionTone.normal,
      ),
  ];
}

/// The quiet line under a row: its time ("09:30" or All day), and its day
/// too when it is overdue.
String agendaDetail(TaskItem t, DateTime today) {
  final r = readDue(t.dueDate);
  if (r == null) return '';
  final day = DateTime.utc(today.year, today.month, today.day);
  if (r.day.isBefore(day)) return dueWords(t.dueDate, today: day);
  return r.clock ?? agendaAllDay;
}

String _keyOf(TaskItem t, DateTime day) {
  final r = readDue(t.dueDate);
  if (r == null) return _none;
  return r.day.isBefore(day) ? _overdue : isoDay(r.day);
}

int _byRank(String a, String b) {
  int rank(String k) => k == _overdue ? 0 : (k == _none ? 2 : 1);
  final byRank = rank(a).compareTo(rank(b));
  return byRank != 0 ? byRank : a.compareTo(b);
}

/// Day first, then an untimed task before a timed one, then by clock.
int _byWhen(TaskItem a, TaskItem b) {
  String when(TaskItem t) {
    final r = readDue(t.dueDate);
    if (r == null) return '';
    return '${isoDay(r.day)} ${r.clock ?? ''}';
  }

  return when(a).compareTo(when(b));
}

String _titleOf(String key, DateTime day) {
  if (key == _overdue) return 'Overdue';
  if (key == _none) return 'No date';
  final d = DateTime.parse(key);
  final gap = DateTime.utc(d.year, d.month, d.day).difference(day).inDays;
  final date = DateFormat('EEE d MMM').format(d);
  return switch (gap) {
    0 => 'Today · $date',
    1 => 'Tomorrow · $date',
    _ => date,
  };
}
