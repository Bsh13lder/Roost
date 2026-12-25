import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../theme/tokens.dart';
import '../widgets/profile_kit.dart';
import 'privacy_models.dart';
import 'privacy_repo.dart';

/// What was hidden: this chat's placeholders with their real values, shown
/// here and nowhere else. A name Roost found on its own gets Always hide,
/// which lists it in Settings → Privacy → Private names.
Future<void> showHiddenSheet(BuildContext context, String threadId) => showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Tokens.panel,
      builder: (_) => HiddenSheet(threadId: threadId),
    );

class HiddenSheet extends ConsumerStatefulWidget {
  const HiddenSheet({super.key, required this.threadId});

  final String threadId;

  @override
  ConsumerState<HiddenSheet> createState() => _HiddenSheetState();
}

class _HiddenSheetState extends ConsumerState<HiddenSheet> {
  List<HiddenRow>? _rows;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final rows = await ref.read(privacyRepoProvider).hidden(widget.threadId);
      if (mounted) setState(() => _rows = rows);
    } catch (e) {
      if (mounted) setState(() => _error = describe(e));
    }
  }

  Future<void> _alwaysHide(HiddenRow row) async {
    setState(() => _error = null);
    try {
      await ref
          .read(privacyRepoProvider)
          .add(row.kind == 'business' ? 'business' : 'person', row.value, const []);
      ref.invalidate(privateNamesProvider);
      if (!mounted) return;
      setState(() => _rows = [
            for (final r in _rows ?? const <HiddenRow>[])
              r.placeholder == row.placeholder ? r.asListed() : r,
          ]);
    } catch (e) {
      if (mounted) setState(() => _error = describe(e));
    }
  }

  @override
  Widget build(BuildContext context) {
    final rows = _rows;
    return SafeArea(
      child: ListView(
        shrinkWrap: true,
        padding: const EdgeInsets.all(Tokens.space4),
        children: [
          const Text(whatWasHidden, style: TextStyle(fontSize: Tokens.fsLead)),
          const SizedBox(height: Tokens.space2),
          const Quiet(hiddenNote),
          if (rows == null && _error == null)
            const Center(child: CircularProgressIndicator()),
          if (rows != null && rows.isEmpty) const Quiet(hiddenEmpty),
          if (rows != null)
            for (final row in rows)
              ListTile(
                contentPadding: EdgeInsets.zero,
                title: Text('${row.placeholder} → ${row.value}'),
                trailing: row.canAlwaysHide
                    ? TextButton(
                        key: Key('hidden-always-${row.placeholder}'),
                        onPressed: () => _alwaysHide(row),
                        child: const Text(alwaysHide))
                    : null,
              ),
          if (_error != null) Quiet(_error!, bad: true),
        ],
      ),
    );
  }
}
