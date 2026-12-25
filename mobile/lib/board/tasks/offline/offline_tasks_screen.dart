import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../theme/tokens.dart';
import '../../../workspace/tasks/section_header.dart';
import '../../../workspace/tasks/task_sections.dart';
import '../task_dates.dart';
import '../task_models.dart';
import 'offline_parts.dart';
import 'offline_queue.dart';
import 'offline_store.dart';
import 'offline_sync.dart';
import 'offline_task_page.dart';
import 'offline_view.dart';

/// Where the offline tasks screen lives; opened from the offline screen.
const offlineTasksPath = '/offline-tasks';

const offlineTasksTitle = 'My tasks';
const offlineTasksLine = 'Offline. Changes sync when Roost is back.';
const waitingTitle = 'Waiting to sync';
const waitingKey = 'waiting';

/// Your tasks with no connection (O1, Offline 2): the kept open list with
/// every change made here, the lines added here waiting to sync, a tick (and
/// untick) on any of them, a tap to change one, and the lines that could not
/// sync. Pull to refresh tries to sync.
class OfflineTasksScreen extends ConsumerStatefulWidget {
  const OfflineTasksScreen({super.key});

  @override
  ConsumerState<OfflineTasksScreen> createState() =>
      _OfflineTasksScreenState();
}

class _OfflineTasksScreenState extends ConsumerState<OfflineTasksScreen> {
  Set<String> _folded = const {};

  void _toggle(String key) => setState(() => _folded = _folded.contains(key)
      ? _folded.difference({key})
      : {..._folded, key});

  @override
  Widget build(BuildContext context) {
    return OfflineScaffold(
      title: offlineTasksTitle,
      bottom: OfflineAddLine(
        onAdd: (text) => ref.read(offlineTasksProvider.notifier).add(text),
      ),
      body: (t, view) => _list(t.notes, view),
    );
  }

  Widget _list(List<String> notes, OfflineView view) {
    final sections = sectionsOf(view.kept);
    return ListView(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.only(bottom: Tokens.space6),
      children: [
        if (notes.isNotEmpty) const OfflineNotesBox(),
        if (view.waiting.isEmpty && sections.isEmpty) const OfflineEmpty(),
        if (view.waiting.isNotEmpty)
          ...offlineSection(
            context, ref,
            TaskSection(key: waitingKey, title: waitingTitle, tasks: view.waiting),
            folded: _folded,
            onToggle: _toggle,
          ),
        for (final s in sections)
          ...offlineSection(context, ref, s,
              folded: _folded,
              onToggle: _toggle,
              detail: (t) => dueWords(t.dueDate)),
      ],
    );
  }
}

/// A section header and its rows, each with its tick, untick and tap.
List<Widget> offlineSection(
  BuildContext context,
  WidgetRef ref,
  TaskSection s, {
  required Set<String> folded,
  required void Function(String key) onToggle,
  String Function(TaskItem t)? detail,
}) {
  final tasks = ref.read(offlineTasksProvider.notifier);
  return [
    SectionHeader(
      key: Key('offline-section-${s.key}'),
      section: s,
      folded: folded.contains(s.key),
      onToggle: () => onToggle(s.key),
    ),
    if (!folded.contains(s.key))
      for (final task in s.tasks)
        OfflineRow(
          key: ValueKey('offline-row-${task.id}'),
          task: task,
          detail: detail?.call(task) ?? '',
          onTick: () => tasks.done(task.id, title: task.title),
          onUntick: () => tasks.undone(task.id),
          onOpen: () => openOfflineTask(context, task.id),
        ),
  ];
}

/// The frame every offline screen shares: the title and the Offline line,
/// the kept data or its error, pull to refresh (a sync), and an add line.
class OfflineScaffold extends ConsumerWidget {
  const OfflineScaffold({
    super.key,
    required this.title,
    required this.body,
    this.bottom,
    this.line = offlineTasksLine,
  });

  final String title;
  final String line;
  final Widget Function(OfflineTasks kept, OfflineView view) body;
  final Widget? bottom;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final kept = ref.watch(offlineTasksProvider);
    final view = ref.watch(offlineViewProvider);
    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(title),
            Text(line,
                style: const TextStyle(
                    color: Tokens.textSecondary, fontSize: Tokens.fsLabel)),
          ],
        ),
      ),
      body: SafeArea(
        child: Column(children: [
          Expanded(
            child: kept.when(
              skipLoadingOnRefresh: true,
              skipLoadingOnReload: true,
              loading: () => const Center(child: CircularProgressIndicator()),
              error: (e, _) => const Center(child: Text(offlineUnreadable)),
              data: (t) => RefreshIndicator(
                onRefresh: () => ref.read(offlineSyncProvider.notifier).sync(),
                child: body(t, view.valueOrNull ?? viewOf(t)),
              ),
            ),
          ),
          ?bottom,
        ]),
      ),
    );
  }
}

/// The "Couldn't sync" lines with their OK, read from the kept copy.
class OfflineNotesBox extends ConsumerWidget {
  const OfflineNotesBox({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final notes = ref.watch(offlineTasksProvider).valueOrNull?.notes ?? const [];
    if (notes.isEmpty) return const SizedBox.shrink();
    return OfflineNotes(
      notes: notes,
      onDismiss: () => ref.read(offlineTasksProvider.notifier).clearNotes(),
    );
  }
}
