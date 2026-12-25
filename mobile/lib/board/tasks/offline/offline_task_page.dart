import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../theme/tokens.dart';
import '../reschedule_sheet.dart';
import '../task_dates.dart';
import '../task_models.dart';
import 'offline_store.dart';
import 'offline_task_steps.dart';
import 'offline_view.dart';

const offlineTaskTitle = 'Task';
const offlineTaskLine = 'Offline. Changes sync when Roost is back.';
const offlineTaskGone = 'This task is no longer here.';
const offlineNoDate = 'No date';
const offlineSaved = 'Saved. It syncs when Roost is back.';
const _priorities = ['urgent', 'high', 'medium', 'low'];

/// Opens one kept task to change it with no connection (Offline 2).
Future<void> openOfflineTask(BuildContext context, String taskId) =>
    Navigator.of(context).push(MaterialPageRoute<void>(
      fullscreenDialog: true,
      builder: (_) => OfflineTaskPage(taskId: taskId),
    ));

/// A kept task's title, notes, priority, due and steps, changed offline.
/// Due and steps apply at once, like the online drawer; the rest saves with
/// Save changes. Only what changed is queued.
class OfflineTaskPage extends ConsumerWidget {
  const OfflineTaskPage({super.key, required this.taskId});

  final String taskId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final task = ref.watch(offlineViewProvider).valueOrNull?.byId(taskId);
    return Scaffold(
      appBar: AppBar(
        title: const Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(offlineTaskTitle),
            Text(offlineTaskLine,
                style: TextStyle(
                    color: Tokens.textSecondary, fontSize: Tokens.fsLabel)),
          ],
        ),
        actions: [
          if (task != null)
            IconButton(
              key: const Key('offline-task-delete'),
              tooltip: 'Delete',
              icon: const Icon(Icons.delete_outline),
              onPressed: () => _delete(context, ref, task),
            ),
        ],
      ),
      body: task == null
          ? const Center(child: Text(offlineTaskGone))
          : _OfflineTaskForm(key: ValueKey(taskId), task: task),
    );
  }

  Future<void> _delete(BuildContext context, WidgetRef ref, TaskItem t) async {
    final nav = Navigator.of(context);
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Delete this task?'),
        content: Text(t.title),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(c, false),
              child: const Text('Cancel')),
          TextButton(
              key: const Key('confirm-delete'),
              onPressed: () => Navigator.pop(c, true),
              child: const Text('Delete',
                  style: TextStyle(color: Tokens.danger))),
        ],
      ),
    );
    if (ok != true) return;
    await ref.read(offlineTasksProvider.notifier).delete(t.id, t.title);
    nav.maybePop();
  }
}

class _OfflineTaskForm extends ConsumerStatefulWidget {
  const _OfflineTaskForm({super.key, required this.task});

  final TaskItem task;

  @override
  ConsumerState<_OfflineTaskForm> createState() => _OfflineTaskFormState();
}

class _OfflineTaskFormState extends ConsumerState<_OfflineTaskForm> {
  late final TaskItem _start = widget.task;
  late final _title = TextEditingController(text: _start.title);
  late final _notes = TextEditingController(text: _start.description ?? '');
  late String _priority = _start.priority;

  @override
  void dispose() {
    _title.dispose();
    _notes.dispose();
    super.dispose();
  }

  /// Only the fields that differ from the task as it was opened.
  Map<String, Object?> get _changes {
    final title = _title.text.trim();
    return {
      if (title.isNotEmpty && title != _start.title) 'title': title,
      if (_notes.text != (_start.description ?? '')) 'description': _notes.text,
      if (_priority != _start.priority) 'priority': _priority,
    };
  }

  Future<void> _save() async {
    final messenger = ScaffoldMessenger.of(context);
    final nav = Navigator.of(context);
    await ref
        .read(offlineTasksProvider.notifier)
        .edit(_start.id, _start.title, _changes);
    messenger.showSnackBar(const SnackBar(content: Text(offlineSaved)));
    nav.maybePop();
  }

  Future<void> _due() async {
    final c = await showRescheduleSheet(context, title: 'Due');
    if (c == null) return;
    await ref
        .read(offlineTasksProvider.notifier)
        .edit(_start.id, widget.task.title, {'due_date': c.wire});
  }

  @override
  Widget build(BuildContext context) {
    final task = widget.task;
    final due = dueWords(task.dueDate);
    return ListView(
      padding: const EdgeInsets.all(Tokens.space4),
      children: [
        TextField(
          key: const Key('offline-task-title'),
          controller: _title,
          decoration: const InputDecoration(labelText: 'Title'),
        ),
        const SizedBox(height: Tokens.space3),
        ListTile(
          key: const Key('offline-task-due'),
          contentPadding: EdgeInsets.zero,
          leading: const Icon(Icons.event_outlined),
          title: const Text('Due'),
          trailing: Text(due.isEmpty ? offlineNoDate : due,
              style: const TextStyle(color: Tokens.textSecondary)),
          onTap: _due,
        ),
        const SizedBox(height: Tokens.space2),
        Wrap(spacing: Tokens.space2, children: [
          for (final p in _priorities)
            ChoiceChip(
              key: Key('offline-priority-$p'),
              label: Text(p[0].toUpperCase() + p.substring(1)),
              selected: _priority == p,
              onSelected: (_) => setState(() => _priority = p),
            ),
        ]),
        const SizedBox(height: Tokens.space3),
        TextField(
          key: const Key('offline-task-notes'),
          controller: _notes,
          minLines: 2,
          maxLines: 6,
          decoration: const InputDecoration(labelText: 'Notes'),
        ),
        const SizedBox(height: Tokens.space4),
        const Text('Steps', style: TextStyle(fontWeight: FontWeight.w600)),
        OfflineSteps(task: task),
        const SizedBox(height: Tokens.space4),
        FilledButton(
          key: const Key('offline-task-save'),
          onPressed: _save,
          child: const Text('Save changes'),
        ),
      ],
    );
  }
}
