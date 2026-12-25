import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../theme/tokens.dart';
import '../widgets/profile_kit.dart';
import 'privacy_models.dart';
import 'privacy_repo.dart';

/// The Add / Edit a private name sheet, shared by Settings and the chat's
/// Hide a name…: kind, name and other spellings (comma-separated). The
/// server's refusal shows under the form. True when saved.
Future<bool> showNameSheet(BuildContext context, {PrivateName? editing}) async {
  final saved = await showModalBottomSheet<bool>(
    context: context,
    isScrollControlled: true,
    backgroundColor: Tokens.panel,
    builder: (_) => NameSheet(editing: editing),
  );
  return saved == true;
}

class NameSheet extends ConsumerStatefulWidget {
  const NameSheet({super.key, this.editing});

  final PrivateName? editing;

  @override
  ConsumerState<NameSheet> createState() => _NameSheetState();
}

class _NameSheetState extends ConsumerState<NameSheet> {
  late String _kind = widget.editing?.kind ?? 'person';
  late final _name = TextEditingController(text: widget.editing?.name ?? '');
  late final _variants = TextEditingController(text: widget.editing?.variants.join(', ') ?? '');
  late final _note = TextEditingController(text: widget.editing?.note ?? '');
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _name.dispose();
    _variants.dispose();
    _note.dispose();
    super.dispose();
  }

  bool get _ready => _name.text.trim().isNotEmpty;

  Future<void> _save() async {
    if (!_ready || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    final repo = ref.read(privacyRepoProvider);
    final name = _name.text.trim();
    final variants = parseVariants(_variants.text);
    final note = _note.text.trim();
    try {
      final editing = widget.editing;
      if (editing == null) {
        await repo.add(_kind, name, variants, note: note);
      } else {
        await repo.edit(editing.id, _kind, name, variants, note: note);
      }
      if (mounted) Navigator.of(context).pop(true);
    } catch (e) {
      if (mounted) setState(() => _error = describe(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Padding(
    padding: EdgeInsets.only(bottom: MediaQuery.viewInsetsOf(context).bottom),
    child: SafeArea(
      child: ListView(
        shrinkWrap: true,
        padding: const EdgeInsets.all(Tokens.space4),
        children: [
          Text(
            widget.editing == null ? addName : editName,
            style: const TextStyle(fontSize: Tokens.fsLead),
          ),
          const SizedBox(height: Tokens.space2),
          Padding(
            padding: const EdgeInsets.only(bottom: Tokens.space2),
            child: DropdownButtonFormField<String>(
              key: const Key('name-kind'),
              initialValue: _kind,
              decoration: const InputDecoration(labelText: kindLabel),
              items: const [
                DropdownMenuItem(value: 'person', child: Text('Person')),
                DropdownMenuItem(value: 'business', child: Text('Business')),
              ],
              onChanged: _busy ? null : (v) => setState(() => _kind = v ?? 'person'),
            ),
          ),
          Padding(
            padding: const EdgeInsets.only(bottom: Tokens.space2),
            child: TextField(
              key: const Key('name-name'),
              controller: _name,
              maxLength: nameMaxChars,
              autocorrect: false,
              enabled: !_busy,
              decoration: const InputDecoration(labelText: nameLabel, counterText: ''),
              onChanged: (_) => setState(() {}),
            ),
          ),
          Padding(
            padding: const EdgeInsets.only(bottom: Tokens.space2),
            child: TextField(
              key: const Key('name-variants'),
              controller: _variants,
              autocorrect: false,
              enabled: !_busy,
              decoration: const InputDecoration(labelText: variantsLabel, helperText: variantsHint),
            ),
          ),
          Padding(
            padding: const EdgeInsets.only(bottom: Tokens.space2),
            child: TextField(
              key: const Key('name-note'),
              controller: _note,
              maxLength: noteMaxChars,
              enabled: !_busy,
              decoration: const InputDecoration(
                labelText: noteLabel,
                helperText: noteHint,
                counterText: '',
              ),
            ),
          ),
          if (_error != null) Quiet(_error!, bad: true),
          Row(
            children: [
              const Spacer(),
              TextButton(
                onPressed: _busy ? null : () => Navigator.of(context).pop(false),
                child: const Text('Cancel'),
              ),
              const SizedBox(width: Tokens.space2),
              FilledButton(
                key: const Key('name-save'),
                onPressed: _busy || !_ready ? null : _save,
                child: const Text('Save'),
              ),
            ],
          ),
        ],
      ),
    ),
  );
}
