import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../api/api_error.dart';
import '../../routines/skips_repo.dart' show skipsRepoProvider;
import '../../theme/tokens.dart';
import '../web_mark.dart';
import 'card_base.dart';

const reloadFailedWords = "Couldn't check this change. Try again.";
const unreadableWords = "Roost can't read this change. Dismiss it.";

String _closedWords(String state) => switch (state) {
  'done' => 'Done',
  'failed' => "Didn't run",
  'dismissed' => 'Dismissed',
  _ => '',
};

/// The rows of a skipped click that say what Do it would send: each box
/// (`draft`, `draft_2`, ...) and the "Not shown" row (`drafts_cut`).
bool _sends(Json row) {
  final key = str(row['key']);
  return key == 'draft' || key.startsWith('draft_') || key == 'drafts_cut';
}

List<Json> _sendRows(Json skip) => [
  for (final r in (skip['rows'] as List? ?? const []))
    if (r is Map && _sends(r.cast<String, dynamic>())) r.cast<String, dynamic>(),
];

/// A skipped change's three chips, in the web's words and order: Do it ·
/// Always for this routine (only when `may_allow`) · Dismiss; only Dismiss
/// when the server says `can_do: false`. Above them, what a skipped click
/// would send, box by box, as plain text. [skip] is the server's skip JSON
/// (only `id` is needed; `state` defaults to open). A 409 loads the skip
/// again and, when it is still open, shows the server's words; a 422 says
/// Roost can't read it; a failed Do it shows the server's text.
/// [onChanged] runs after any answer (My turn reloads).
class SkipChips extends ConsumerStatefulWidget {
  const SkipChips({
    super.key,
    required this.skip,
    this.showTitle = false,
    this.onChanged,
  });
  final Json skip;
  final bool showTitle;
  final VoidCallback? onChanged;

  @override
  ConsumerState<SkipChips> createState() => _SkipChipsState();
}

class _SkipChipsState extends ConsumerState<SkipChips> {
  late Json _skip = widget.skip;
  String? _note;
  bool _unreadable = false;
  bool _busy = false;

  String get _id => str(_skip['id']);
  bool get _open => str(_skip['state'], 'open') == 'open';

  @override
  void didUpdateWidget(SkipChips old) {
    super.didUpdateWidget(old);
    if (!identical(old.skip, widget.skip)) _skip = widget.skip;
  }

  Future<void> _reload() async {
    try {
      final found = await ref.read(skipsRepoProvider).byIds([_id]);
      if (mounted && found.isNotEmpty) setState(() => _skip = found.first);
    } catch (_) {
      if (mounted) setState(() => _note = reloadFailedWords);
    }
  }

  Future<void> _act(String action) async {
    setState(() {
      _busy = true;
      _note = null;
    });
    try {
      final r = await ref.read(skipsRepoProvider).act(_id, action);
      if (!mounted) return;
      setState(() {
        _skip =
            (r['skip'] as Map?)?.cast<String, dynamic>() ??
            (action == 'dismiss' ? {..._skip, 'state': 'dismissed'} : _skip);
        _note = action == 'dismiss' ? null : (r['text'] as String?);
      });
      // A failed Do it keeps its reason in view: My turn reloads only for a
      // change that is closed for good.
      if (str(_skip['state']) != 'failed') widget.onChanged?.call();
    } on ApiException catch (e) {
      if (e.status == 409) {
        await _reload();
        if (mounted && _open && _note == null) {
          setState(() => _note = e.message);      // still open: say why (no room for Always, or it can't run)
        } else if (_note == null) {
          widget.onChanged?.call();
        }
      } else if (mounted) {
        setState(() {
          _unreadable = e.status == 422;
          _note = _unreadable ? unreadableWords : e.message;
        });
      }
    } catch (_) {
      if (mounted) setState(() => _note = reloadFailedWords);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final title = str(_skip['title']);
    final closed = _closedWords(str(_skip['state']));
    final canDo = !_unreadable && _skip['can_do'] != false;   // an older server has no can_do: Do it stays
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        // the mark on its own line: beside it, a long title was squeezed into a narrow column
        if (widget.showTitle && title.isNotEmpty) ...[
          if (_skip['tainted'] == true) const WebMark(),
          Text('Skipped: $title'),
        ],
        for (final r in _sendRows(_skip))
          Text(
            '${str(r['label'])}: ${str(r['value'])}',
            style: const TextStyle(color: Tokens.textSecondary),
          ),
        if (_open)
          Wrap(
            spacing: Tokens.space2,
            children: [
              if (canDo) _chip('Do it', 'do'),
              if (_skip['may_allow'] == true && canDo)
                _chip('Always for this routine', 'allow'),
              _chip('Dismiss', 'dismiss'),
            ],
          )
        else if (closed.isNotEmpty)
          Text(closed, style: const TextStyle(color: Tokens.textSecondary)),
        if (_note != null && _note!.isNotEmpty) CardError(_note!),
      ],
    );
  }

  Widget _chip(String label, String action) => ActionChip(
    label: Text(label),
    onPressed: _busy ? null : () => _act(action),
  );
}

/// A Report's skipped changes (`skip_ids`): loaded in any state, one
/// [SkipChips] each. Draws nothing while loading or when none are found.
class ReportSkips extends ConsumerStatefulWidget {
  const ReportSkips({super.key, required this.ids});
  final List<String> ids;

  @override
  ConsumerState<ReportSkips> createState() => _ReportSkipsState();
}

class _ReportSkipsState extends ConsumerState<ReportSkips> {
  late final Future<List<Json>> _load = ref
      .read(skipsRepoProvider)
      .byIds(widget.ids);

  @override
  Widget build(BuildContext context) => FutureBuilder<List<Json>>(
    future: _load,
    builder: (_, snap) => Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        for (final s in snap.data ?? const <Json>[])
          SkipChips(key: ValueKey('skip-${s['id']}'), skip: s, showTitle: true),
      ],
    ),
  );
}
