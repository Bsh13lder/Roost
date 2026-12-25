import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../api/providers.dart';
import '../../door/door_repo.dart';
import '../../door/roads.dart';
import '../../theme/tokens.dart';
import '../../widgets/grouped_card.dart';
import '../../widgets/profile_kit.dart';

const connectionTitle = 'Connection';
const connectionAdd = 'Add this phone';
const connectionRemove = 'Remove';
const connectionInUse = 'In use';
const connectionNotSetUp = "The private road isn't set up on this Mac.";
const connectionNote =
    'The private road reaches Roost from anywhere with a certificate kept only on this phone.';

String connectionOn(String label) => 'Private road: On · $label';

/// Settings → Connection: this phone's private road. With its certificate kept: "Private road: On · <label>"
/// and Remove; without: Add this phone, only while signed in and once the Mac has said its relay is set up
/// (else one quiet line says it isn't). The line under it names the road in use.
class ConnectionGroup extends ConsumerStatefulWidget {
  const ConnectionGroup({super.key});

  @override
  ConsumerState<ConnectionGroup> createState() => _ConnectionState();
}

class _ConnectionState extends ConsumerState<ConnectionGroup> {
  bool _busy = false;
  String? _problem;

  /// What the Mac said: its relay is set up, or not. Null until it has answered.
  bool? _configured;
  String? _checkedFor;

  @override
  void initState() {
    super.initState();
    // The kept session loads after the first frame: ask once it is there (and again for another sign-in).
    ref.listenManual(authProvider, (_, auth) => _onAuth(auth), fireImmediately: true);
  }

  void _onAuth(AuthState auth) {
    final token = auth.token;
    if (!auth.ready || token == null || token == _checkedFor) return;
    _checkedFor = token;
    _check();
  }

  /// Is the relay set up on this Mac, and is this phone still on its list?
  Future<void> _check() async {
    try {
      final configured = await ref.read(doorSetupProvider).check();
      if (mounted) setState(() => _configured = configured);
    } catch (e) {
      // Nothing to show: the tile still says what the phone keeps.
      debugPrint('Roost could not check the private road: $e');
    }
  }

  Future<void> _run(Future<void> Function() change) async {
    setState(() {
      _busy = true;
      _problem = null;
    });
    try {
      await change();
    } catch (e) {
      debugPrint('Roost could not change the private road: $e');
      if (mounted) setState(() => _problem = describe(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  String _roadInUse(String? relayUrl, String typedUrl) {
    final all = roads(relayUrl: relayUrl, tailscaleUrl: typedUrl);
    final answered = ref.watch(roadInUseProvider);
    final road = answered != null && all.contains(answered) ? answered : all.first;
    return roadName(road, relayUrl: relayUrl);
  }

  @override
  Widget build(BuildContext context) {
    final auth = ref.watch(authProvider);
    final identity = ref.watch(doorProvider);
    final setup = ref.read(doorSetupProvider);
    return GroupedCard(label: connectionTitle, caption: connectionNote, children: [
      CardBody(
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          if (identity != null)
            Row(children: [
              Expanded(
                  child: Text(connectionOn(identity.label),
                      style: const TextStyle(fontSize: Tokens.fsLead))),
              TextButton(
                  key: const Key('connection-remove'),
                  onPressed: _busy ? null : () => _run(setup.remove),
                  child: const Text(connectionRemove)),
            ])
          else if (auth.signedIn && _configured == true)
            FilledButton(
                key: const Key('connection-add'),
                onPressed: _busy ? null : () => _run(setup.add),
                child: const Text(connectionAdd))
          else if (auth.signedIn && _configured == false)
            const Quiet(connectionNotSetUp),
          Row(children: [
            const Text(connectionInUse,
                style: TextStyle(color: Tokens.textSecondary, fontSize: Tokens.fsLabel)),
            const SizedBox(width: Tokens.space2),
            Text(_roadInUse(identity?.relayUrl, auth.baseUrl),
                key: const Key('connection-road'),
                style: const TextStyle(fontSize: Tokens.fsLabel)),
          ]),
          if (_problem != null) Quiet(_problem!, bad: true),
        ]),
      ),
    ]);
  }
}
