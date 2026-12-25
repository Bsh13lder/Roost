import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../api/providers.dart';
import '../live/live_connection.dart';
import '../theme/tokens.dart';
import 'my_turn.dart';

const _waitingText = 'Waiting for you in a routine';

/// A card opened or closed, or the socket came back. Not every message, as
/// My turn does: a chat gets many.
const _reloadOn = {'approval_card', 'snapshot'};

/// The run log of a routine of this bot whose card waits for you, or null.
final waitingLogProvider = FutureProvider.autoDispose.family<String?, String>((ref, botId) async {
  final sub = ref.read(frameBusProvider).stream
      .where((f) => _reloadOn.contains(f['type']))
      .listen((_) => ref.invalidateSelf());
  ref.onDispose(sub.cancel);
  final cards = await ref.watch(apiClientProvider).get('/api/approvals');
  if (cards is! List) return null;
  final rows = approvalRows([
    for (final c in cards)
      if (c is Map && c['routine_id'] is String) c.cast<String, dynamic>(),
  ], {botId: ''});
  return rows.firstOrNull?.to;
});

/// One line in a bot's chat while a card of one of its routines waits (owner,
/// 2026-12-22): the card shows in that routine's run log, not here, and a
/// card's notification opens this chat. A tap opens the log.
class WaitingInRoutine extends ConsumerWidget {
  const WaitingInRoutine({super.key, required this.botId});

  final String botId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final log = ref.watch(waitingLogProvider(botId)).valueOrNull;
    if (log == null) return const SizedBox.shrink();
    return ListTile(
      key: const Key('waiting-in-routine'),
      dense: true,
      leading: const Text('!', style: TextStyle(color: Tokens.dangerText, fontWeight: FontWeight.w700)),
      title: const Text(_waitingText),
      trailing: const Text('Open'),
      onTap: () => context.push(log),
    );
  }
}
