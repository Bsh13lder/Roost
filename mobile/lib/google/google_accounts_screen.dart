import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../theme/tokens.dart';
import '../widgets/profile_kit.dart';
import 'google_api.dart';

/// Google's return address only works on the Mac, so adding and signing in again happen there.
const googleMacLine = 'Do this on your Mac: Settings → Google accounts.';
const _emptyText = 'No Google accounts yet.';

String _whatsOn(GoogleAccountRow a) => switch ((a.gmail, a.drive)) {
      (true, true) => 'Gmail and Drive',
      (true, false) => 'Gmail',
      (false, true) => 'Drive',
      _ => 'Nothing switched on',
    };

String _stateWords(GoogleAccountRow a) =>
    a.expired ? 'Sign in again needed' : 'Connected';

String? _renewWords(GoogleAccountRow a) {
  final days = a.signInAgainInDays;
  if (a.expired || days == null) return null;
  return days == 1 ? 'Sign in again in 1 day' : 'Sign in again in $days days';
}

/// Settings → Google accounts: the accounts, which bots may use each, and Disconnect.
class GoogleAccountsScreen extends ConsumerWidget {
  const GoogleAccountsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final accounts = ref.watch(googleAccountsProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('Google accounts')),
      body: ListView(
        padding: const EdgeInsets.symmetric(vertical: Tokens.space2),
        children: [
          ...accounts.when(
            data: (rows) => rows.isEmpty
                ? [const _Pad(Quiet(_emptyText))]
                : [for (final a in rows) _AccountCard(account: a)],
            error: (e, _) => [
              _Pad(Quiet(describe(e), bad: true)),
              TextButton(
                  onPressed: () => ref.invalidate(googleAccountsProvider),
                  child: const Text('Try again')),
            ],
            loading: () => const [Center(child: CircularProgressIndicator())],
          ),
          const SizedBox(height: Tokens.space2),
          InfoCard(children: const [
            ListTile(
              leading: Icon(Icons.add),
              title: Text('Add an account'),
              subtitle: Text(googleMacLine),
            ),
          ]),
        ],
      ),
    );
  }
}

class _Pad extends StatelessWidget {
  const _Pad(this.child);
  final Widget child;

  @override
  Widget build(BuildContext context) => Padding(
      padding: const EdgeInsets.symmetric(horizontal: Tokens.space4),
      child: child);
}

class _AccountCard extends ConsumerWidget {
  const _AccountCard({required this.account});
  final GoogleAccountRow account;

  Future<void> _bots(BuildContext context, WidgetRef ref) async {
    final chosen = await showDialog<List<String>>(
      context: context,
      builder: (_) => _WhichBots(account: account),
    );
    if (chosen == null || !context.mounted) return;
    final ok = await attempt(
        context, () => ref.read(googleRepoProvider).setBots(account.id, chosen));
    if (ok) ref.invalidate(googleAccountsProvider);
  }

  Future<void> _disconnect(BuildContext context, WidgetRef ref) async {
    if (!await confirm(context, 'Disconnect ${account.name}?', 'Disconnect',
        body: 'Your bots can no longer reach ${account.email}. '
            'You can connect it again on your Mac.')) {
      return;
    }
    if (!context.mounted) return;
    final ok = await attempt(
        context, () => ref.read(googleRepoProvider).disconnect(account.id));
    if (ok) ref.invalidate(googleAccountsProvider);
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final renew = _renewWords(account);
    final subtle = const TextStyle(
        color: Tokens.textSecondary, fontSize: Tokens.fsLabel);
    return InfoCard(children: [
      ListTile(
        title: Text(account.name),
        subtitle: Text('${account.email} · ${_whatsOn(account)}', style: subtle),
        trailing: Text(_stateWords(account),
            style: TextStyle(
                fontSize: Tokens.fsLabel,
                color: account.expired ? Tokens.dangerText : Tokens.textSecondary)),
      ),
      if (account.expired || renew != null)
        ListTile(
          dense: true,
          title: Text(renew ?? 'Sign in again'),
          subtitle: const Text(googleMacLine),
        ),
      ListTile(
        key: Key('google-bots-${account.id}'),
        title: const Text('Which bots'),
        trailing: Text('${account.botIds.length}', style: subtle),
        onTap: () => _bots(context, ref),
      ),
      ListTile(
        key: Key('google-disconnect-${account.id}'),
        title: const Text('Disconnect',
            style: TextStyle(color: Tokens.dangerText)),
        onTap: () => _disconnect(context, ref),
      ),
    ]);
  }
}

/// The bots that may use an account, ticked in an in-app dialog; Save answers the full list.
class _WhichBots extends ConsumerStatefulWidget {
  const _WhichBots({required this.account});
  final GoogleAccountRow account;

  @override
  ConsumerState<_WhichBots> createState() => _WhichBotsState();
}

class _WhichBotsState extends ConsumerState<_WhichBots> {
  late final Set<String> _on = {...widget.account.botIds};

  @override
  Widget build(BuildContext context) {
    final bots = ref.watch(googleBotsProvider);
    return AlertDialog(
      title: Text('Which bots may use ${widget.account.name}?'),
      content: SizedBox(
        width: double.maxFinite,
        child: bots.when(
          data: (rows) => ListView(shrinkWrap: true, children: [
            for (final b in rows)
              CheckboxListTile(
                title: Text(b.name),
                value: _on.contains(b.id),
                onChanged: (v) => setState(() => v == true ? _on.add(b.id) : _on.remove(b.id)),
              ),
          ]),
          error: (e, _) => Text(describe(e)),
          loading: () => const Center(child: CircularProgressIndicator()),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
        TextButton(
          onPressed: () {
            // Keep the bots' own order: the list the gateway gave, then any unknown ones already on.
            final order = ref.read(googleBotsProvider).valueOrNull?.map((b) => b.id).toList() ?? const <String>[];
            final picked = [
              for (final id in order) if (_on.contains(id)) id,
              for (final id in _on) if (!order.contains(id)) id,
            ];
            Navigator.pop(context, picked);
          },
          child: const Text('Save'),
        ),
      ],
    );
  }
}
