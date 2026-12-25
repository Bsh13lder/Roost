import 'package:flutter/material.dart';

import '../../../theme/tokens.dart';
import '../../../workspace/tasks/todo_check.dart';
import '../task_models.dart';

const offlineUnreadable = "Your kept tasks couldn't be read.";
const offlineEmptyLine =
    'No tasks kept on this phone yet. Open Tasks once while Roost is '
    'reachable, and they stay here for times like this.';
const offlineAddHint = 'Add a task';
const offlineNotesDismiss = 'OK';

/// One task row: the round check, the title and a quiet [detail] line (its
/// due, or its time in the agenda). A done row (ticked here, waiting to
/// sync) is struck through and its check takes the tick back ([onUntick]).
/// A tap on the words opens the task ([onOpen]).
class OfflineRow extends StatelessWidget {
  const OfflineRow({
    super.key,
    required this.task,
    required this.onTick,
    this.onUntick,
    this.onOpen,
    this.detail = '',
  });

  final TaskItem task;
  final VoidCallback onTick;
  final VoidCallback? onUntick;
  final VoidCallback? onOpen;
  final String detail;

  @override
  Widget build(BuildContext context) {
    final done = task.isDone;
    return InkWell(
      key: Key('offline-open-${task.id}'),
      onTap: onOpen,
      child: ConstrainedBox(
        constraints: const BoxConstraints(minHeight: Tokens.rowMinHeight),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: Tokens.space4),
          child: Row(children: [
            TodoCheck(
              key: Key('offline-check-${task.id}'),
              priority: task.priority,
              done: done,
              onChanged: done ? (onUntick ?? () {}) : onTick,
            ),
            const SizedBox(width: Tokens.space3),
            Expanded(child: _words(done)),
          ]),
        ),
      ),
    );
  }

  Widget _words(bool done) => Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            task.title,
            style: TextStyle(
              color: done ? Tokens.textSecondary : Tokens.text,
              decoration: done ? TextDecoration.lineThrough : null,
            ),
          ),
          if (detail.isNotEmpty)
            Text(detail,
                style: const TextStyle(
                    color: Tokens.textSecondary, fontSize: Tokens.fsLabel)),
        ],
      );
}

/// The "Couldn't sync" lines (O7), each listed until you dismiss them.
class OfflineNotes extends StatelessWidget {
  const OfflineNotes({super.key, required this.notes, required this.onDismiss});

  final List<String> notes;
  final VoidCallback onDismiss;

  @override
  Widget build(BuildContext context) {
    return Container(
      margin: const EdgeInsets.all(Tokens.space3),
      padding: const EdgeInsets.all(Tokens.space3),
      decoration: BoxDecoration(
        color: Tokens.warnTint,
        borderRadius: BorderRadius.circular(Tokens.radiusMd),
      ),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              for (final n in notes)
                Text(n, style: const TextStyle(color: Tokens.warnText)),
            ],
          ),
        ),
        TextButton(
          key: const Key('offline-notes-dismiss'),
          onPressed: onDismiss,
          child: const Text(offlineNotesDismiss),
        ),
      ]),
    );
  }
}

class OfflineEmpty extends StatelessWidget {
  const OfflineEmpty({super.key});

  @override
  Widget build(BuildContext context) => const Padding(
        key: Key('offline-empty'),
        padding: EdgeInsets.all(Tokens.space6),
        child: Text(offlineEmptyLine,
            textAlign: TextAlign.center,
            style: TextStyle(color: Tokens.textSecondary)),
      );
}

/// The add line: a typed quick line is kept as typed and read by Roost when
/// it syncs (O3, O4). The Money screen uses it for an expense line, with
/// its own [hint] and [keyName] ("offline-add" makes "offline-add-field").
class OfflineAddLine extends StatefulWidget {
  const OfflineAddLine({
    super.key,
    required this.onAdd,
    this.hint = offlineAddHint,
    this.keyName = 'offline-add',
  });

  final Future<void> Function(String text) onAdd;
  final String hint;
  final String keyName;

  @override
  State<OfflineAddLine> createState() => _OfflineAddLineState();
}

class _OfflineAddLineState extends State<OfflineAddLine> {
  final _text = TextEditingController();

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  Future<void> _add() async {
    final line = _text.text.trim();
    if (line.isEmpty) return;
    _text.clear();
    await widget.onAdd(line);
  }

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.fromLTRB(
          Tokens.space3, Tokens.space2, Tokens.space2, Tokens.space2),
      decoration: const BoxDecoration(
        color: Tokens.panel,
        border: Border(top: BorderSide(color: Tokens.border)),
      ),
      child: Row(children: [
        Expanded(
          child: TextField(
            key: Key('${widget.keyName}-field'),
            controller: _text,
            textInputAction: TextInputAction.done,
            decoration: InputDecoration(hintText: widget.hint),
            onSubmitted: (_) => _add(),
          ),
        ),
        IconButton(
          key: Key(widget.keyName),
          tooltip: widget.hint,
          icon: const Icon(Icons.add_circle),
          onPressed: _add,
        ),
      ]),
    );
  }
}
