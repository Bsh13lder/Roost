import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../api/api_error.dart';
import '../theme/tokens.dart';
import '../widgets/profile_kit.dart';
import 'name_sheet.dart';
import 'privacy_models.dart';
import 'privacy_repo.dart';

/// Settings → Privacy → Private names: the people and businesses Roost hides
/// from the AI, each with its other spellings. Delete asks first.
class PrivateNamesScreen extends ConsumerWidget {
  const PrivateNamesScreen({super.key});

  Future<void> _add(BuildContext context, WidgetRef ref) async {
    if (await showNameSheet(context)) ref.invalidate(privateNamesProvider);
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final names = ref.watch(privateNamesProvider);
    return Scaffold(
      appBar: AppBar(
        title: const Text(privateNamesTitle),
        actions: [
          IconButton(
            key: const Key('names-add'),
            tooltip: addName,
            icon: const Icon(Icons.add),
            onPressed: () => _add(context, ref),
          ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.symmetric(vertical: Tokens.space2),
        children: [
          const _Suggestions(),
          ...names.when(
            data: (rows) => rows.isEmpty
                ? [const _Pad(Quiet(privateNamesEmpty))]
                : [for (final n in rows) _NameRow(entry: n)],
            error: (e, _) => [
              _Pad(Quiet(describe(e), bad: true)),
              TextButton(
                onPressed: () => ref.invalidate(privateNamesProvider),
                child: const Text('Try again'),
              ),
            ],
            loading: () => const [Center(child: CircularProgressIndicator())],
          ),
          const SizedBox(height: Tokens.space2),
          const _Pad(Quiet(privateNamesNote)),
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
    child: child,
  );
}

class _NameRow extends ConsumerWidget {
  const _NameRow({required this.entry});

  final PrivateName entry;

  Future<void> _edit(BuildContext context, WidgetRef ref) async {
    if (await showNameSheet(context, editing: entry)) ref.invalidate(privateNamesProvider);
  }

  Future<void> _delete(BuildContext context, WidgetRef ref) async {
    if (!await confirm(context, deleteNameQuestion(entry.name), 'Delete')) return;
    if (!context.mounted) return;
    final ok = await attempt(context, () => ref.read(privacyRepoProvider).delete(entry.id));
    if (ok) ref.invalidate(privateNamesProvider);
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) => InfoCard(
    children: [
      ListTile(
        contentPadding: const EdgeInsets.symmetric(horizontal: Tokens.space3),
        title: Text(entry.name),
        subtitle: Text(
          entry.note.isEmpty ? entry.detail : '${entry.detail}\n${entry.note}',
          style: const TextStyle(color: Tokens.textSecondary, fontSize: Tokens.fsLabel),
        ),
        onTap: () => _edit(context, ref),
        trailing: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            TextButton(
              key: Key('name-edit-${entry.id}'),
              onPressed: () => _edit(context, ref),
              child: const Text('Edit'),
            ),
            TextButton(
              key: Key('name-delete-${entry.id}'),
              onPressed: () => _delete(context, ref),
              child: const Text('Delete', style: TextStyle(color: Tokens.dangerText)),
            ),
          ],
        ),
      ),
    ],
  );
}

/// "Found in your chats": names the finder suggests. Hide asks for an
/// optional note in a small sheet; Don't hide drops the row at once.
class _Suggestions extends ConsumerWidget {
  const _Suggestions();

  // A suggestion that is gone (404) just leaves the list; any other failure is shown and the row stays.
  Future<void> _goneIs404(Future<Object?> Function() job) async {
    try {
      await job();
    } on ApiException catch (e) {
      if (e.status != 404) rethrow;
    }
  }

  Future<void> _hide(BuildContext context, WidgetRef ref, NameSuggestion s) async {
    final note = await showModalBottomSheet<String>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Tokens.panel,
      builder: (_) => _NoteSheet(name: s.name),
    );
    if (note == null || !context.mounted) return;
    final ok = await attempt(
      context,
      () => _goneIs404(() => ref.read(privacyRepoProvider).hideSuggestion(s.id, note)),
    );
    if (ok) {
      ref.invalidate(nameSuggestionsProvider);
      ref.invalidate(privateNamesProvider);
    }
  }

  Future<void> _dismiss(BuildContext context, WidgetRef ref, NameSuggestion s) async {
    final ok = await attempt(
      context,
      () => _goneIs404(() => ref.read(privacyRepoProvider).dismissSuggestion(s.id)),
    );
    if (ok) ref.invalidate(nameSuggestionsProvider);
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final rows = ref.watch(nameSuggestionsProvider).valueOrNull ?? const <NameSuggestion>[];
    if (rows.isEmpty) return const SizedBox.shrink();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const _Pad(Quiet(suggestionsTitle)),
        for (final s in rows)
          InfoCard(
            children: [
              ListTile(
                contentPadding: const EdgeInsets.symmetric(horizontal: Tokens.space3),
                title: Text(s.name),
                subtitle: s.seen > 1
                    ? Text(
                        seenTimes(s.seen),
                        style: const TextStyle(
                          color: Tokens.textSecondary,
                          fontSize: Tokens.fsLabel,
                        ),
                      )
                    : null,
                trailing: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    TextButton(
                      key: Key('suggest-hide-${s.id}'),
                      onPressed: () => _hide(context, ref, s),
                      child: const Text(hideAction),
                    ),
                    TextButton(
                      key: Key('suggest-dismiss-${s.id}'),
                      onPressed: () => _dismiss(context, ref, s),
                      child: const Text(dontHideAction),
                    ),
                  ],
                ),
              ),
            ],
          ),
        const SizedBox(height: Tokens.space2),
      ],
    );
  }
}

class _NoteSheet extends StatefulWidget {
  const _NoteSheet({required this.name});

  final String name;

  @override
  State<_NoteSheet> createState() => _NoteSheetState();
}

class _NoteSheetState extends State<_NoteSheet> {
  final _note = TextEditingController();

  @override
  void dispose() {
    _note.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Padding(
    padding: EdgeInsets.only(bottom: MediaQuery.viewInsetsOf(context).bottom),
    child: SafeArea(
      child: ListView(
        shrinkWrap: true,
        padding: const EdgeInsets.all(Tokens.space4),
        children: [
          Text(widget.name, style: const TextStyle(fontSize: Tokens.fsLead)),
          const SizedBox(height: Tokens.space2),
          TextField(
            key: const Key('suggest-note'),
            controller: _note,
            maxLength: noteMaxChars,
            decoration: const InputDecoration(
              labelText: noteLabel,
              helperText: noteHint,
              counterText: '',
            ),
          ),
          Row(
            children: [
              const Spacer(),
              TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Cancel')),
              const SizedBox(width: Tokens.space2),
              FilledButton(
                key: const Key('suggest-hide-confirm'),
                onPressed: () => Navigator.of(context).pop(_note.text.trim()),
                child: const Text(hideAction),
              ),
            ],
          ),
        ],
      ),
    ),
  );
}
