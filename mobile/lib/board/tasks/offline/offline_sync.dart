import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../api/api_error.dart';
import '../../../api/providers.dart';
import '../../../api/reachability.dart';
import '../../common/format.dart';
import '../../money/money_api.dart';
import '../task_models.dart';
import '../task_repo.dart';
import 'offline_queue.dart';
import 'offline_store.dart';
import 'offline_view.dart';

/// The open list the offline screen keeps (the Tasks tab's `sort=due`).
const keptListQuery = {'sort': 'due'};

/// The first server-error status: the Mac's gateway is down or restarting
/// (`tailscale serve` answers 502 then), never a refusal of the change.
const _serverErrorFrom = 500;
const _notFound = 404;

/// Answers that mean "not now", never "no": the change stays queued. Null
/// is no answer at all (a network miss); 401 is a session to sign in again;
/// a 5xx is the gateway down or restarting.
bool _keepForLater(int? status) =>
    status == null ||
    status == 401 ||
    status == 403 ||
    status == 429 ||
    status >= _serverErrorFrom;

/// What one change's send came to.
enum _Sent { synced, refused, gone, stop }

typedef _Result = ({_Sent sent, String? taskId, String? stepId});

const _Result _stop = (sent: _Sent.stop, taskId: null, stepId: null);
const _Result _ok = (sent: _Sent.synced, taskId: null, stepId: null);

/// What a sync round came to: how many changes left the queue, and whether
/// any of them was an expense (so the kept money loads again).
typedef SyncRound = ({int handled, bool money});

/// Sends the offline changes to the gateway (O7): oldest first, one at a
/// time. A network miss or a server error stops the round and keeps the
/// rest; any other refusal (a 4xx) drops that one change with a "Couldn't
/// sync" note. A 404 means the task (or step) is gone on the Mac: a tick or
/// a delete counts as synced, an edit is listed once (Offline 2).
class OfflineSync {
  const OfflineSync(this._repo, this._money, this._tasks);

  final TaskRepo _repo;
  final MoneyApi _money;
  final OfflineTasksController _tasks;

  Future<SyncRound> run() async {
    var handled = 0;
    var money = false;
    while (true) {
      final queue = (await _tasks.current()).queue;
      if (queue.isEmpty) return (handled: handled, money: money);
      final head = queue.first;
      final r = await _send(head);
      switch (r.sent) {
        case _Sent.stop:
          return (handled: handled, money: money);
        case _Sent.synced:
          await _tasks.apply(
              (t) => t.synced(head, taskId: r.taskId, stepId: r.stepId));
        case _Sent.gone:
          await _tasks.apply((t) => t.gone(head));
        case _Sent.refused:
          await _tasks.apply((t) => t.refused(head));
      }
      handled++;
      money = money || head is QueuedExpense;
    }
  }

  Future<_Result> _send(QueuedChange change) async {
    try {
      return await _deliver(change);
    } on ApiException catch (e) {
      if (_keepForLater(e.status)) return _stop;
      final made = change is QueuedAdd || change is QueuedExpense;
      if (e.status == _notFound && !made) {
        return (sent: _Sent.gone, taskId: null, stepId: null);
      }
      debugPrint('offline sync: refused (${e.status}) ${e.message}');
      return (sent: _Sent.refused, taskId: null, stepId: null);
    }
  }

  Future<_Result> _deliver(QueuedChange c) async {
    switch (c) {
      case QueuedAdd():
        final made = await _repo.createOffline(c.toBody());
        return (sent: _Sent.synced, taskId: made.id, stepId: null);
      case QueuedDone():
        await _repo.complete(c.taskId);
      case QueuedEdit():
        await _repo.update(c.taskId, Map.of(c.fields));
      case QueuedDelete():
        await _repo.remove(c.taskId);
      case QueuedStepAdd():
        final task = await _repo.addStepFor(c.taskId, c.title);
        return (sent: _Sent.synced, taskId: null, stepId: _newStep(task, c));
      case QueuedStepEdit():
        await _repo.patchStep(c.taskId, c.stepId, Map.of(c.fields));
      case QueuedStepDelete():
        await _repo.deleteStep(c.taskId, c.stepId);
      case QueuedExpense():
        await _money.createOffline(c.toBody());
    }
    return _ok;
  }

  /// The step the server just added: the last one with the title sent.
  static String? _newStep(TaskItem task, QueuedStepAdd c) {
    for (final s in task.steps.reversed) {
      if (s.title == c.title) return s.id;
    }
    return task.steps.isEmpty ? null : task.steps.last.id;
  }
}

/// Keeps the last [offlineMoneyDays] days of money as the server reckons
/// them, for the offline Money screen (Offline 2).
Future<void> keepRecentMoney(
    MoneyApi api, OfflineTasksController tasks) async {
  final today = DateTime.parse(appTodayIso());
  final from =
      isoDay(today.subtract(const Duration(days: offlineMoneyDays - 1)));
  await tasks.keepMoney(await api.range(from, isoDay(today)));
}

/// True while a sync round runs. It starts when Roost answers again after
/// being offline, and on pull to refresh; after a round that sent anything
/// the lists load again from the server (O8).
class OfflineSyncer extends Notifier<bool> {
  bool _gone = false;

  @override
  bool build() {
    _gone = false;
    ref.onDispose(() => _gone = true);
    ref.listen<bool>(offlineProvider, (was, now) {
      if (was == true && !now) unawaited(sync());
    });
    // A phone closed while offline sends what waits once it is open again.
    ref.listen(authProvider, (was, now) {
      if (now.signedIn && was?.signedIn != true) Future.microtask(sync);
    }, fireImmediately: true);
    return false;
  }

  Future<void> sync() async {
    if (_gone || state || !ref.read(authProvider).signedIn) return;
    state = true;
    try {
      final tasks = ref.read(offlineTasksProvider.notifier);
      final round = await OfflineSync(ref.read(taskRepoProvider),
              ref.read(moneyApiProvider), tasks)
          .run();
      if (round.handled > 0) await _reload(tasks, money: round.money);
    } on Object catch (e) {
      debugPrint('offline sync: stopped ($e)');
    } finally {
      if (!_gone) state = false;
    }
  }

  /// O8: the server's lists replace the kept copy, and every task screen
  /// loads again.
  Future<void> _reload(OfflineTasksController tasks,
      {required bool money}) async {
    ref.invalidate(taskListProvider);
    ref.invalidate(taskCountsProvider);
    try {
      final open = await ref.read(taskRepoProvider).query(keptListQuery);
      await tasks.keep(open);
      if (money) await keepRecentMoney(ref.read(moneyApiProvider), tasks);
    } on ApiException catch (e) {
      debugPrint('offline sync: reload missed (${e.message})');
    }
  }
}

final offlineSyncProvider =
    NotifierProvider<OfflineSyncer, bool>(OfflineSyncer.new);

/// The kept list as the offline screen shows it, with every waiting change
/// on it (ticks show as done).
List<TaskItem> keptWithTicks(OfflineTasks t) => viewOf(t).kept;
