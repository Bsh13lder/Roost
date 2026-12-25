import 'package:flutter/foundation.dart';

// The changes made with no connection (docs/plans/2026-11-08-roost-offline-
// tasks.md, O3–O8 and Offline 2). Each one is immutable; the queue keeps them
// in the order they were made and sends them oldest first.

/// The title a change shows in a note when it has none of its own.
const _untitledTick = 'a ticked task';
const _untitledTask = 'a task';

/// The task fields an offline edit may change, as `PATCH /api/tasks/{id}`
/// names them.
const offlineEditFields = {'title', 'description', 'priority', 'due_date'};

/// The step fields an offline step edit may change.
const offlineStepFields = {'title', 'done'};

/// One change made while Roost could not be reached.
@immutable
sealed class QueuedChange {
  const QueuedChange();

  Map<String, dynamic> toJson();

  /// The words a "Couldn't sync" note shows for it.
  String get line;

  /// The task it is about (a real id, or a waiting add's client id); null
  /// for an expense.
  String? get taskId => null;

  /// The same change pointed at [id] (a waiting add's real task id).
  QueuedChange onTask(String id) => this;

  /// Null for a shape this phone does not know (kept data from elsewhere).
  static QueuedChange? fromJson(Map<String, dynamic> j) => switch (j['kind']) {
        'add' => QueuedAdd(
            clientId: '${j['client_id']}',
            text: '${j['text']}',
            typedAt: '${j['typed_at']}',
          ),
        'done' => QueuedDone(
            taskId: '${j['task_id']}', title: j['title'] as String?),
        'edit' => QueuedEdit(
            taskId: '${j['task_id']}',
            title: '${j['title']}',
            fields: _fields(j['fields'], offlineEditFields),
          ),
        'delete' =>
          QueuedDelete(taskId: '${j['task_id']}', title: '${j['title']}'),
        'step_add' => QueuedStepAdd(
            taskId: '${j['task_id']}',
            stepId: '${j['step_id']}',
            title: '${j['title']}',
          ),
        'step_edit' => QueuedStepEdit(
            taskId: '${j['task_id']}',
            stepId: '${j['step_id']}',
            title: '${j['title']}',
            fields: _fields(j['fields'], offlineStepFields),
          ),
        'step_delete' => QueuedStepDelete(
            taskId: '${j['task_id']}',
            stepId: '${j['step_id']}',
            title: '${j['title']}',
          ),
        'expense' => QueuedExpense(
            clientId: '${j['client_id']}',
            text: '${j['text']}',
            typedAt: '${j['typed_at']}',
          ),
        _ => null,
      };
}

Map<String, Object?> _fields(Object? raw, Set<String> allowed) =>
    Map.unmodifiable({
      if (raw is Map)
        for (final e in raw.entries)
          if (allowed.contains('${e.key}')) '${e.key}': e.value,
    });

/// A quick line typed offline: sent as is, read by the server with
/// `now = typedAt` (O3, O4).
final class QueuedAdd extends QueuedChange {
  const QueuedAdd(
      {required this.clientId, required this.text, required this.typedAt});

  final String clientId;
  final String text;

  /// ISO 8601 with the phone's offset ("2026-11-08T14:03:05+01:00").
  final String typedAt;

  @override
  String get line => text;

  @override
  Map<String, dynamic> toJson() =>
      {'kind': 'add', 'client_id': clientId, 'text': text, 'typed_at': typedAt};

  /// The body for `POST /api/tasks/offline`.
  Map<String, dynamic> toBody() =>
      {'client_id': clientId, 'text': text, 'typed_at': typedAt};
}

/// A tick offline (O6). [taskId] is a real task id, or the client id of a
/// [QueuedAdd] still waiting, swapped for the real id once that add syncs.
final class QueuedDone extends QueuedChange {
  const QueuedDone({required this.taskId, this.title});

  @override
  final String taskId;
  final String? title;

  @override
  String get line => title ?? _untitledTick;

  @override
  Map<String, dynamic> toJson() =>
      {'kind': 'done', 'task_id': taskId, 'title': title};

  QueuedDone withTask(String id) => QueuedDone(taskId: id, title: title);

  @override
  QueuedChange onTask(String id) => withTask(id);
}

/// A task's title, notes, priority or due changed offline: only the fields
/// that changed, the newest value of each (last write wins per field).
final class QueuedEdit extends QueuedChange {
  const QueuedEdit(
      {required this.taskId, required this.title, required this.fields});

  @override
  final String taskId;

  /// The task's title when the edit was made, for a note.
  final String title;

  /// `PATCH /api/tasks/{id}` fields; `due_date` is the text the server reads
  /// ("2026-11-16" or "2026-11-16T09:30"), null clears it.
  final Map<String, Object?> fields;

  @override
  String get line => title.isEmpty ? _untitledTask : title;

  @override
  Map<String, dynamic> toJson() =>
      {'kind': 'edit', 'task_id': taskId, 'title': title, 'fields': fields};

  /// This edit with [more] on top: a field set again keeps the newer value.
  QueuedEdit merged(Map<String, Object?> more, {String? title}) => QueuedEdit(
        taskId: taskId,
        title: title ?? this.title,
        fields: Map.unmodifiable({...fields, ...more}),
      );

  @override
  QueuedChange onTask(String id) =>
      QueuedEdit(taskId: id, title: title, fields: fields);
}

/// A task deleted offline. A 404 (already gone) counts as synced.
final class QueuedDelete extends QueuedChange {
  const QueuedDelete({required this.taskId, required this.title});

  @override
  final String taskId;
  final String title;

  @override
  String get line => title.isEmpty ? _untitledTask : title;

  @override
  Map<String, dynamic> toJson() =>
      {'kind': 'delete', 'task_id': taskId, 'title': title};
}

/// The changes about one step of a task.
sealed class QueuedStepChange extends QueuedChange {
  const QueuedStepChange();

  /// A real step id, or the client id a [QueuedStepAdd] gave it.
  String get stepId;

  /// The same change pointed at the step's real id.
  QueuedStepChange onStep(String id);
}

/// A step added offline. [stepId] is a client id until the server answers.
final class QueuedStepAdd extends QueuedStepChange {
  const QueuedStepAdd(
      {required this.taskId, required this.stepId, required this.title});

  @override
  final String taskId;
  @override
  final String stepId;
  final String title;

  @override
  String get line => title;

  @override
  Map<String, dynamic> toJson() => {
        'kind': 'step_add',
        'task_id': taskId,
        'step_id': stepId,
        'title': title,
      };

  @override
  QueuedChange onTask(String id) =>
      QueuedStepAdd(taskId: id, stepId: stepId, title: title);

  @override
  QueuedStepChange onStep(String id) =>
      QueuedStepAdd(taskId: taskId, stepId: id, title: title);
}

/// A step renamed or ticked offline: only what changed.
final class QueuedStepEdit extends QueuedStepChange {
  const QueuedStepEdit({
    required this.taskId,
    required this.stepId,
    required this.title,
    required this.fields,
  });

  @override
  final String taskId;
  @override
  final String stepId;

  /// The step's title when the change was made, for a note.
  final String title;
  final Map<String, Object?> fields;

  @override
  String get line => title;

  @override
  Map<String, dynamic> toJson() => {
        'kind': 'step_edit',
        'task_id': taskId,
        'step_id': stepId,
        'title': title,
        'fields': fields,
      };

  QueuedStepEdit merged(Map<String, Object?> more) => QueuedStepEdit(
        taskId: taskId,
        stepId: stepId,
        title: title,
        fields: Map.unmodifiable({...fields, ...more}),
      );

  @override
  QueuedChange onTask(String id) => QueuedStepEdit(
      taskId: id, stepId: stepId, title: title, fields: fields);

  @override
  QueuedStepChange onStep(String id) => QueuedStepEdit(
      taskId: taskId, stepId: id, title: title, fields: fields);
}

/// A step deleted offline. A 404 counts as synced.
final class QueuedStepDelete extends QueuedStepChange {
  const QueuedStepDelete(
      {required this.taskId, required this.stepId, required this.title});

  @override
  final String taskId;
  @override
  final String stepId;
  final String title;

  @override
  String get line => title;

  @override
  Map<String, dynamic> toJson() => {
        'kind': 'step_delete',
        'task_id': taskId,
        'step_id': stepId,
        'title': title,
      };

  @override
  QueuedChange onTask(String id) =>
      QueuedStepDelete(taskId: id, stepId: stepId, title: title);

  @override
  QueuedStepChange onStep(String id) =>
      QueuedStepDelete(taskId: taskId, stepId: id, title: title);
}

/// An expense line typed offline: sent as is to `POST /api/money/offline`,
/// read by the server with `now = typedAt`.
final class QueuedExpense extends QueuedChange {
  const QueuedExpense(
      {required this.clientId, required this.text, required this.typedAt});

  final String clientId;
  final String text;
  final String typedAt;

  @override
  String get line => text;

  @override
  Map<String, dynamic> toJson() => {
        'kind': 'expense',
        'client_id': clientId,
        'text': text,
        'typed_at': typedAt,
      };

  Map<String, dynamic> toBody() =>
      {'client_id': clientId, 'text': text, 'typed_at': typedAt};
}
