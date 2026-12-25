import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../api/models.dart';
import '../../routines/skips_repo.dart' show skipsRepoProvider;
import 'card_base.dart';
import 'skip_chips.dart';

/// The chat's `skip_note` line (a handoff's or room's skipped change, role
/// activity): its words, then the skip's chips once the server has answered
/// for its state. Body JSON: `{skip_id, title, text}`.
class SkipNoteLine extends ConsumerStatefulWidget {
  const SkipNoteLine({super.key, required this.message});
  final Message message;

  @override
  ConsumerState<SkipNoteLine> createState() => _SkipNoteState();
}

class _SkipNoteState extends ConsumerState<SkipNoteLine> {
  Json? _skip;

  @override
  void initState() {
    super.initState();
    final id = str(decodeBody(widget.message.body)?['skip_id']);
    if (id.isNotEmpty) _load(id);
  }

  Future<void> _load(String id) async {
    try {
      final found = await ref.read(skipsRepoProvider).byIds([id]);
      if (mounted && found.isNotEmpty) setState(() => _skip = found.first);
    } catch (_) {
      // the line stays words only; the chips come back on the next open
    }
  }

  @override
  Widget build(BuildContext context) {
    final d = decodeBody(widget.message.body);
    final text = str(d?['text']);
    if (text.isEmpty) return QuietLine(widget.message.body);
    return Column(
      children: [
        QuietLine(text),
        if (_skip != null)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: SkipChips(
              key: ValueKey('skip-${_skip!['id']}'),
              skip: _skip!,
            ),
          ),
      ],
    );
  }
}
