import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../theme/tokens.dart';
import '../task_models.dart';
import 'offline_store.dart';

const offlineAddStepHint = 'Add a step';

/// A task's steps with no connection (Offline 2): tick, rename (tap the
/// words), delete, and add. Each change is kept at once and waits to sync.
class OfflineSteps extends ConsumerStatefulWidget {
  const OfflineSteps({super.key, required this.task});

  final TaskItem task;

  @override
  ConsumerState<OfflineSteps> createState() => _OfflineStepsState();
}

class _OfflineStepsState extends ConsumerState<OfflineSteps> {
  final _add = TextEditingController();

  @override
  void dispose() {
    _add.dispose();
    super.dispose();
  }

  OfflineTasksController get _tasks => ref.read(offlineTasksProvider.notifier);

  Future<void> _addStep() async {
    final title = _add.text.trim();
    if (title.isEmpty) return;
    _add.clear();
    await _tasks.addStep(widget.task.id, title);
  }

  Future<void> _rename(TaskStep s) async {
    final title = await showDialog<String>(
      context: context,
      builder: (_) => _RenameStep(title: s.title),
    );
    if (title == null || title.isEmpty || title == s.title) return;
    await _tasks.editStep(widget.task.id, s.id, s.title, {'title': title});
  }

  @override
  Widget build(BuildContext context) {
    final id = widget.task.id;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      for (final s in widget.task.steps)
        Row(key: ValueKey('offline-step-${s.id}'), children: [
          Checkbox(
            key: Key('offline-step-check-${s.id}'),
            value: s.done,
            onChanged: (v) =>
                _tasks.editStep(id, s.id, s.title, {'done': v == true}),
          ),
          Expanded(
            child: InkWell(
              onTap: () => _rename(s),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: Tokens.space2),
                child: Text(s.title,
                    style: TextStyle(
                      color: s.done ? Tokens.textSecondary : Tokens.text,
                      decoration: s.done ? TextDecoration.lineThrough : null,
                    )),
              ),
            ),
          ),
          IconButton(
            key: Key('offline-step-delete-${s.id}'),
            tooltip: 'Delete step',
            icon: const Icon(Icons.close, size: 18),
            onPressed: () => _tasks.deleteStep(id, s.id, s.title),
          ),
        ]),
      Row(children: [
        Expanded(
          child: TextField(
            key: const Key('offline-step-field'),
            controller: _add,
            textInputAction: TextInputAction.done,
            decoration: const InputDecoration(hintText: offlineAddStepHint),
            onSubmitted: (_) => _addStep(),
          ),
        ),
        IconButton(
          key: const Key('offline-step-add'),
          tooltip: offlineAddStepHint,
          icon: const Icon(Icons.add),
          onPressed: _addStep,
        ),
      ]),
    ]);
  }
}

/// The Edit step dialog; it owns its text, so closing it never uses a
/// disposed controller.
class _RenameStep extends StatefulWidget {
  const _RenameStep({required this.title});

  final String title;

  @override
  State<_RenameStep> createState() => _RenameStepState();
}

class _RenameStepState extends State<_RenameStep> {
  late final _text = TextEditingController(text: widget.title);

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Edit step'),
        content: TextField(
            key: const Key('offline-step-rename'),
            controller: _text,
            autofocus: true),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Cancel')),
          TextButton(
              key: const Key('offline-step-save'),
              onPressed: () => Navigator.pop(context, _text.text.trim()),
              child: const Text('Save')),
        ],
      );
}
