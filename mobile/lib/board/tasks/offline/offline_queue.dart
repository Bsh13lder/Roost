import 'dart:math';

import 'package:flutter/foundation.dart';

import '../task_models.dart';
import 'offline_changes.dart';

export 'offline_changes.dart';

// The offline shapes (docs/plans/2026-11-08-roost-offline-tasks.md): the kept
// open list and money, the changes made with no connection, and the lines
// that could not sync. All immutable; every change returns a new value.

/// How a change that the server refused is listed (O7).
const couldNotSyncPrefix = "Couldn't sync: ";

/// The most "Couldn't sync" lines kept; older ones fall off.
const offlineNotesMax = 20;

typedef KeptJson = Map<String, dynamic>;

/// Everything the phone keeps for offline use (O2, Offline 2).
@immutable
class OfflineTasks {
  const OfflineTasks({
    this.kept = const [],
    this.queue = const [],
    this.notes = const [],
    this.money,
    this.moneyAt,
  });

  static const empty = OfflineTasks();

  /// The last open-task list the Tasks tab saw (`sort=due`).
  final List<TaskItem> kept;

  /// Oldest first.
  final List<QueuedChange> queue;

  /// "Couldn't sync: …" lines, newest last.
  final List<String> notes;

  /// The last `GET /api/money/range` the Money tab kept: rows and the
  /// server's sums, shown as they were (never added up on the phone).
  final KeptJson? money;

  /// When [money] was kept (ISO 8601).
  final String? moneyAt;

  factory OfflineTasks.fromJson(Map<String, dynamic> j) => OfflineTasks(
        kept: List.unmodifiable([
          for (final t in (j['kept'] as List? ?? const []))
            TaskItem.fromJson((t as Map).cast<String, dynamic>()),
        ]),
        queue: List.unmodifiable([
          for (final q in (j['queue'] as List? ?? const []))
            ?QueuedChange.fromJson((q as Map).cast<String, dynamic>()),
        ]),
        notes: List.unmodifiable(
            [for (final n in (j['notes'] as List? ?? const [])) '$n']),
        money: j['money'] is Map
            ? Map.unmodifiable((j['money'] as Map).cast<String, dynamic>())
            : null,
        moneyAt: j['money_at'] as String?,
      );

  Map<String, dynamic> toJson() => {
        'kept': [for (final t in kept) t.toJson()],
        'queue': [for (final q in queue) q.toJson()],
        'notes': notes,
        if (money != null) 'money': money,
        if (moneyAt != null) 'money_at': moneyAt,
      };

  OfflineTasks _with({
    List<TaskItem>? kept,
    List<QueuedChange>? queue,
    List<String>? notes,
    KeptJson? money,
    String? moneyAt,
  }) =>
      OfflineTasks(
        kept: kept ?? this.kept,
        queue: queue == null ? this.queue : List.unmodifiable(queue),
        notes: notes == null ? this.notes : List.unmodifiable(notes),
        money: money ?? this.money,
        moneyAt: moneyAt ?? this.moneyAt,
      );

  OfflineTasks withKept(List<TaskItem> list) =>
      _with(kept: List.unmodifiable(list));

  OfflineTasks withMoney(KeptJson range, String at) =>
      _with(money: Map.unmodifiable(range), moneyAt: at);

  OfflineTasks withChange(QueuedChange change) =>
      _with(queue: [...queue, change]);

  OfflineTasks withoutNotes() => _with(notes: const []);

  OfflineTasks _noted(List<QueuedChange> rest, String line) {
    final added = [...notes, '$couldNotSyncPrefix$line'];
    final from = max(0, added.length - offlineNotesMax);
    return _with(queue: rest, notes: added.sublist(from));
  }

  List<QueuedChange> _without(bool Function(QueuedChange q) drop) =>
      [for (final q in queue) if (!drop(q)) q];

  // ---- Changes made offline ----------------------------------------------

  /// O6: a tick, once per task.
  OfflineTasks tick(String taskId, {String? title}) => tickedIds.contains(taskId)
      ? this
      : withChange(QueuedDone(taskId: taskId, title: title));

  /// Untick: a tick still waiting is taken back; nothing is sent.
  OfflineTasks untick(String taskId) =>
      _with(queue: _without((q) => q is QueuedDone && q.taskId == taskId));

  /// An edit: folded into the task's waiting edit, if any (last write wins
  /// per field), else queued.
  OfflineTasks edit(String taskId, String title, Map<String, Object?> fields) {
    if (fields.isEmpty) return this;
    final i = queue.indexWhere((q) => q is QueuedEdit && q.taskId == taskId);
    if (i < 0) {
      return withChange(QueuedEdit(
          taskId: taskId, title: title, fields: Map.unmodifiable(fields)));
    }
    final next = [...queue];
    next[i] = (queue[i] as QueuedEdit).merged(fields);
    return _with(queue: next);
  }

  /// A delete. A task added offline simply leaves the queue with every
  /// change on it; a kept one drops its waiting changes and is deleted.
  OfflineTasks delete(String taskId, String title) {
    final rest = _without(
        (q) => q.taskId == taskId || (q is QueuedAdd && q.clientId == taskId));
    if (isWaitingAdd(taskId)) return _with(queue: rest);
    return _with(queue: [...rest, QueuedDelete(taskId: taskId, title: title)]);
  }

  OfflineTasks addStep(String taskId, String stepId, String title) =>
      withChange(QueuedStepAdd(taskId: taskId, stepId: stepId, title: title));

  /// A step renamed or ticked: folded into its waiting edit, if any.
  OfflineTasks editStep(
      String taskId, String stepId, String title, Map<String, Object?> fields) {
    if (fields.isEmpty) return this;
    final i = queue.indexWhere((q) =>
        q is QueuedStepEdit && q.taskId == taskId && q.stepId == stepId);
    if (i < 0) {
      return withChange(QueuedStepEdit(
          taskId: taskId,
          stepId: stepId,
          title: title,
          fields: Map.unmodifiable(fields)));
    }
    final next = [...queue];
    next[i] = (queue[i] as QueuedStepEdit).merged(fields);
    return _with(queue: next);
  }

  /// A step deleted. One added offline leaves the queue with its changes.
  OfflineTasks deleteStep(String taskId, String stepId, String title) {
    bool onStep(QueuedChange q) =>
        q is QueuedStepChange && q.taskId == taskId && q.stepId == stepId;
    final waiting = queue.any((q) => q is QueuedStepAdd && onStep(q));
    final rest = _without(onStep);
    if (waiting) return _with(queue: rest);
    return _with(queue: [
      ...rest,
      QueuedStepDelete(taskId: taskId, stepId: stepId, title: title),
    ]);
  }

  // ---- What a sync came to ------------------------------------------------

  /// [head] synced: it leaves the queue. An add's changes now point at the
  /// task the server made ([taskId]); a step add's at its real [stepId].
  OfflineTasks synced(QueuedChange head, {String? taskId, String? stepId}) {
    final rest = _without((q) => identical(q, head));
    if (head is QueuedAdd && taskId != null) {
      return _with(queue: [
        for (final q in rest) q.taskId == head.clientId ? q.onTask(taskId) : q,
      ]);
    }
    if (head is QueuedStepAdd && stepId != null) {
      return _with(queue: [
        for (final q in rest)
          q is QueuedStepChange &&
                  q.taskId == head.taskId &&
                  q.stepId == head.stepId
              ? q.onStep(stepId)
              : q,
      ]);
    }
    return _with(queue: rest);
  }

  /// The server refused [head]: it leaves the queue with a note, and so do
  /// the changes waiting on an add that will never exist.
  OfflineTasks refused(QueuedChange head) {
    bool tiedTo(QueuedChange q) => switch (head) {
          QueuedAdd() => q.taskId == head.clientId,
          QueuedStepAdd() => q is QueuedStepChange &&
              q.taskId == head.taskId &&
              q.stepId == head.stepId,
          _ => false,
        };
    return _noted(_without((q) => identical(q, head) || tiedTo(q)), head.line);
  }

  /// [head] met a 404: its task (or step) is gone on the Mac. That counts as
  /// synced; an edit is listed once, and the changes left on the same task
  /// (or step) go with it.
  OfflineTasks gone(QueuedChange head) => switch (head) {
        QueuedEdit() || QueuedStepAdd() => _noted(
            _without((q) => identical(q, head) || q.taskId == head.taskId),
            head.line),
        QueuedStepEdit() => _noted(
            _without((q) =>
                identical(q, head) ||
                (q is QueuedStepChange &&
                    q.taskId == head.taskId &&
                    q.stepId == head.stepId)),
            head.line),
        _ => synced(head),
      };

  // ---- Reads --------------------------------------------------------------

  /// The ids (real or client) ticked offline and not yet synced.
  Set<String> get tickedIds =>
      {for (final q in queue) if (q is QueuedDone) q.taskId};

  List<QueuedAdd> get waitingAdds =>
      [for (final q in queue) if (q is QueuedAdd) q];

  List<QueuedExpense> get waitingExpenses =>
      [for (final q in queue) if (q is QueuedExpense) q];

  bool isWaitingAdd(String id) =>
      queue.any((q) => q is QueuedAdd && q.clientId == id);
}

/// [t] as ISO 8601 with its own offset, so the server reads the moment as
/// the phone meant it ("tomorrow" is the day after you typed it).
String isoWithOffset(DateTime t) {
  String two(int n) => n.toString().padLeft(2, '0');
  final offset = t.timeZoneOffset;
  final sign = offset.isNegative ? '-' : '+';
  final mins = offset.inMinutes.abs();
  final wall = '${t.year.toString().padLeft(4, '0')}-${two(t.month)}-'
      '${two(t.day)}T${two(t.hour)}:${two(t.minute)}:${two(t.second)}';
  return '$wall$sign${two(mins ~/ 60)}:${two(mins % 60)}';
}

/// A random version 4 UUID, from the platform's secure random source.
String newClientId() {
  final r = Random.secure();
  final b = [for (var i = 0; i < 16; i++) r.nextInt(256)];
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  final hex = [for (final x in b) x.toRadixString(16).padLeft(2, '0')].join();
  return '${hex.substring(0, 8)}-${hex.substring(8, 12)}-'
      '${hex.substring(12, 16)}-${hex.substring(16, 20)}-${hex.substring(20)}';
}
