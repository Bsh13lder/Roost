import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../theme/tokens.dart';
import '../common/format.dart';
import '../common/widgets.dart';
import '../tasks/offline/offline_parts.dart';
import '../tasks/offline/offline_queue.dart';
import '../tasks/offline/offline_store.dart';
import '../tasks/offline/offline_tasks_screen.dart';
import '../tasks/task_dates.dart';
import 'expense_rows.dart';

/// Where the offline Money screen lives; opened from the offline screen.
const offlineMoneyPath = '/offline-money';

const offlineMoneyTitle = 'Money';
const offlineMoneyLine = 'Offline. New expenses sync when Roost is back.';
const offlineMoneyEmpty =
    'No money kept on this phone yet. Open Money once while Roost is '
    'reachable, and the last $offlineMoneyDays days stay here.';
const offlineExpenseHint = 'Add an expense… try “€12 lunch yesterday”';

/// "As of Sun 15 Nov, 10:00": when the kept money was loaded.
String moneyAsOf(String? at) => at == null ? '' : 'As of ${momentWords(at)}';

/// Your recent money with no connection (Offline 2): the expenses and the
/// totals exactly as the server reckoned them when kept (never added up on
/// the phone), the lines added here waiting to sync, and an expense line.
class OfflineMoneyScreen extends ConsumerWidget {
  const OfflineMoneyScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return OfflineScaffold(
      title: offlineMoneyTitle,
      line: offlineMoneyLine,
      bottom: OfflineAddLine(
        hint: offlineExpenseHint,
        keyName: 'offline-expense',
        onAdd: (text) =>
            ref.read(offlineTasksProvider.notifier).addExpense(text),
      ),
      body: (kept, _) => _list(kept),
    );
  }

  Widget _list(OfflineTasks kept) {
    final money = kept.money;
    final waiting = kept.waitingExpenses;
    return ListView(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.only(bottom: Tokens.space6),
      children: [
        const OfflineNotesBox(),
        if (waiting.isNotEmpty) ...[
          const SectionTitle(waitingTitle, key: Key('offline-money-waiting')),
          for (final e in waiting)
            ListTile(
              key: Key('offline-expense-${e.clientId}'),
              dense: true,
              leading: const Icon(Icons.schedule, size: 18),
              title: Text(e.text),
            ),
        ],
        if (money == null)
          const BoardNote(offlineMoneyEmpty, key: Key('offline-money-empty'))
        else
          ..._kept(money, kept.moneyAt),
      ],
    );
  }

  List<Widget> _kept(Map<String, dynamic> money, String? at) {
    final summary = (money['summary'] as Map?) ?? const {};
    final from = money['from'] as String?;
    final empty = (money['expenses'] as List? ?? const []).isEmpty;
    return [
      Padding(
        padding: const EdgeInsets.fromLTRB(
            Tokens.space4, Tokens.space3, Tokens.space4, 0),
        child: Text(moneyAsOf(at),
            key: const Key('offline-money-asof'),
            style: const TextStyle(color: Tokens.textSecondary)),
      ),
      RangeSummaryLine(
        count: (summary['count'] as num?)?.toInt() ?? 0,
        totals: (summary['totals'] as Map?) ?? const {},
        currency: money['currency'] as String? ?? '',
        label: from == null ? '' : 'since ${dayLabel(from)}',
      ),
      if (empty)
        const BoardNote('Nothing spent in these days.')
      else
        ExpenseDays(range: money, onOpen: (_) {}),
    ];
  }
}
