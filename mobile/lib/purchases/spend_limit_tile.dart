import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../theme/tokens.dart';
import '../widgets/grouped_card.dart';
import '../widgets/profile_kit.dart';
import 'purchases_repo.dart';

/// Settings → Spend limit (buy on your word, owner 2026-12-10): the most one purchase may cost when you ask a bot
/// to buy; 0 means it always asks. Save shows only once the number differs from the saved one; the bounds are the
/// server's to say.
class SpendLimitGroup extends ConsumerStatefulWidget {
  const SpendLimitGroup({super.key});

  @override
  ConsumerState<SpendLimitGroup> createState() => _SpendLimitState();
}

class _SpendLimitState extends ConsumerState<SpendLimitGroup> {
  final _box = TextEditingController();
  num? _saved;
  bool _saving = false;
  String? _problem;

  @override
  void initState() {
    super.initState();
    _box.addListener(_typed);
    _load();
  }

  @override
  void dispose() {
    _box.dispose();
    super.dispose();
  }

  void _typed() {
    if (mounted) setState(() {});
  }

  void _show(num limit) {
    if (!mounted) return;
    setState(() => _saved = limit);
    _box.text = plainNumber(limit);
  }

  Future<void> _load() async {
    try {
      _show(await ref.read(purchasesRepoProvider).limit());
    } catch (e) {
      debugPrint('Roost could not load the spend limit: $e');
      if (mounted) setState(() => _problem = describe(e));
    }
  }

  Future<void> _save() async {
    final limit = readUpTo(_box.text);
    if (limit == null || limit.isNaN) {
      setState(() => _problem = spendLimitNotANumber);
      return;
    }
    setState(() {
      _saving = true;
      _problem = null;
    });
    try {
      _show(await ref.read(purchasesRepoProvider).setLimit(limit));
      ref.invalidate(spendLimitProvider); // the Permissions card's buying line
    } catch (e) {
      debugPrint('Roost could not save the spend limit: $e');
      if (mounted) setState(() => _problem = describe(e));
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final saved = _saved;
    final changed = saved != null && _box.text.trim() != plainNumber(saved);
    return GroupedCard(label: spendLimitTitle, caption: spendLimitNote, children: [
      CardBody(
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            const ExcludeSemantics(
                child: Text(spendLimitSign,
                    style: TextStyle(
                        color: Tokens.textSecondary, fontSize: Tokens.fsLead))),
            const SizedBox(width: Tokens.space2),
            Expanded(child: _field(saved)),
            if (changed) ...[
              const SizedBox(width: Tokens.space3),
              FilledButton(
                  onPressed: _saving ? null : _save,
                  child: const Text(spendLimitSave)),
            ],
          ]),
          if (_problem != null) Quiet(_problem!, bad: true),
        ]),
      ),
    ]);
  }

  Widget _field(num? saved) => Semantics(
        label: spendLimitTitle,
        child: TextField(
          key: const Key('spend-limit'),
          controller: _box,
          enabled: saved != null && !_saving,
          autocorrect: false,
          enableSuggestions: false,
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          inputFormatters: [
            LengthLimitingTextInputFormatter(moneyBoxMaxChars)
          ],
          decoration: const InputDecoration(isDense: true),
          onSubmitted: (_) => _save(),
        ),
      );
}
