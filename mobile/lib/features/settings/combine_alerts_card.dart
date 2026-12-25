import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../notify/notify_prefs.dart';
import '../../notify/notify_providers.dart';
import '../../widgets/grouped_card.dart';

const combineLabel = "Combine a bot's messages";
const combineCaption = "A bot's quick replies and Reports after its first one become one quiet notification. "
    'Cards and reminders always come on their own.';

/// Settings → Notifications: the switch that folds a bot's quick messages.
class CombineAlertsCard extends ConsumerWidget {
  const CombineAlertsCard({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final p = ref.watch(notifyPrefsProvider).valueOrNull ?? const NotifyPrefs();
    return GroupedCard(caption: combineCaption, children: [
      SwitchRow(
        switchKey: const Key('alert-combine'),
        label: combineLabel,
        value: p.combine,
        onChanged: (v) => ref.read(notifyPrefsProvider.notifier).change(p.copyWith(combine: v)),
      ),
    ]);
  }
}
