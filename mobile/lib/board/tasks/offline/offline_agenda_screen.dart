import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../theme/tokens.dart';
import '../../../util/app_time.dart';
import '../../../workspace/tasks/task_sections.dart';
import '../task_dates.dart';
import 'offline_agenda.dart';
import 'offline_parts.dart';
import 'offline_tasks_screen.dart';
import 'offline_view.dart';

/// Where the offline agenda lives; opened from the offline screen.
const offlineCalendarPath = '/offline-calendar';

const offlineCalendarTitle = 'Calendar';
const waitingDateLine = 'Its date is read when it syncs';

/// The line under the title: offline, and which clock the times are on.
String offlineCalendarLine() =>
    'Offline. Times are ${zoneCity()} time.';

/// Your kept tasks by day with their times, with no connection (Offline 2).
/// A tap opens a task to change it; ticks work as on My tasks.
class OfflineAgendaScreen extends ConsumerStatefulWidget {
  const OfflineAgendaScreen({super.key});

  @override
  ConsumerState<OfflineAgendaScreen> createState() =>
      _OfflineAgendaScreenState();
}

class _OfflineAgendaScreenState extends ConsumerState<OfflineAgendaScreen> {
  Set<String> _folded = const {};

  void _toggle(String key) => setState(() => _folded = _folded.contains(key)
      ? _folded.difference({key})
      : {..._folded, key});

  @override
  Widget build(BuildContext context) {
    return OfflineScaffold(
      title: offlineCalendarTitle,
      line: offlineCalendarLine(),
      body: (_, view) => _list(view),
    );
  }

  Widget _list(OfflineView view) {
    final today = appToday();
    final days = agendaOf(view.kept, today);
    return ListView(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.only(bottom: Tokens.space6),
      children: [
        const OfflineNotesBox(),
        if (view.waiting.isEmpty && days.isEmpty) const OfflineEmpty(),
        for (final s in days)
          ...offlineSection(context, ref, s,
              folded: _folded,
              onToggle: _toggle,
              detail: (t) => agendaDetail(t, today)),
        if (view.waiting.isNotEmpty)
          ...offlineSection(
            context, ref,
            TaskSection(key: waitingKey, title: waitingTitle, tasks: view.waiting),
            folded: _folded,
            onToggle: _toggle,
            detail: (t) => t.dueDate == null ? waitingDateLine : dueWords(t.dueDate),
          ),
      ],
    );
  }
}
