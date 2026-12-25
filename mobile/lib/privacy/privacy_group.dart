import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../theme/tokens.dart';
import '../widgets/grouped_card.dart';
import '../widgets/profile_kit.dart';
import 'privacy_models.dart';
import 'privacy_repo.dart';

String namesCount(AsyncValue<List<PrivateName>> names) => names.when(
  data: (rows) => '${rows.length} ${rows.length == 1 ? 'name' : 'names'}',
  error: (_, _) => "Couldn't load",
  loading: () => '',
);

/// Settings' Privacy card: Private names (with its count) and the switch that
/// also finds names you did not list, with the name model's state under it.
class PrivacyGroup extends ConsumerStatefulWidget {
  const PrivacyGroup({super.key});

  @override
  ConsumerState<PrivacyGroup> createState() => _PrivacyGroupState();
}

class _PrivacyGroupState extends ConsumerState<PrivacyGroup> {
  PrivacySettings? _settings;
  String? _error;
  Timer? _poll;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _poll?.cancel();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      _apply(await ref.read(privacyRepoProvider).settings());
    } catch (e) {
      if (mounted) setState(() => _error = describe(e));
    }
  }

  // While the name model downloads, ask again every few seconds until it settles.
  void _apply(PrivacySettings next) {
    if (!mounted) return;
    setState(() => _settings = next);
    if (next.downloading) {
      _poll ??= Timer.periodic(modelPollInterval, (_) => _load());
    } else {
      _poll?.cancel();
      _poll = null;
    }
  }

  Future<void> _change(bool on) async {
    setState(() => _error = null);
    try {
      _apply(await ref.read(privacyRepoProvider).setFindNames(on));
    } catch (e) {
      if (mounted) setState(() => _error = describe(e));
    }
  }

  @override
  Widget build(BuildContext context) {
    final settings = _settings;
    final count = namesCount(ref.watch(privateNamesProvider));
    return GroupedCard(
      label: privacyGroupTitle,
      children: [
        NavRow(
          key: const Key('settings-private-names'),
          icon: Icons.visibility_off_outlined,
          label: privateNamesTitle,
          value: count,
          onTap: () => context.push('/private-names'),
        ),
        SwitchListTile(
          key: const Key('privacy-find-names'),
          contentPadding: const EdgeInsets.symmetric(horizontal: Tokens.space3),
          title: const Text(findNamesLabel),
          subtitle: settings != null && settings.stateWords.isNotEmpty
              ? Text(settings.stateWords, key: const Key('privacy-model-state'))
              : null,
          value: settings?.findNames ?? false,
          onChanged: settings == null ? null : _change,
        ),
        const Padding(
          padding: EdgeInsets.symmetric(horizontal: Tokens.space4),
          child: Quiet(findNamesNote),
        ),
        if (_error != null)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: Tokens.space4),
            child: Quiet(_error!, bad: true),
          ),
      ],
    );
  }
}
