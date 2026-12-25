import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../api/api_error.dart';
import '../theme/tokens.dart';
import 'skips_repo.dart';

const loadFailed = "Couldn't load what this routine may always do.";

/// What you told a routine it may always do ("Allowed by you: delete a task"),
/// each with Remove, under the routine's schedule. Draws nothing with none.
class AllowancesList extends ConsumerStatefulWidget {
  const AllowancesList({super.key, required this.routineId});
  final String routineId;

  @override
  ConsumerState<AllowancesList> createState() => _AllowancesListState();
}

class _AllowancesListState extends ConsumerState<AllowancesList> {
  List<Json> _rows = const [];
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final rows = await ref
          .read(skipsRepoProvider)
          .allowances(widget.routineId);
      if (mounted) {
        setState(() {
          _rows = rows;
          _error = null;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() => _error = e is ApiException ? e.message : loadFailed);
      }
    }
  }

  Future<void> _remove(String id) async {
    try {
      await ref.read(skipsRepoProvider).removeAllowance(widget.routineId, id);
    } on ApiException catch (e) {
      if (e.status != 404) {
        if (mounted) {
          setState(() => _error = e.message);
        }
        return;
      }
    }
    if (!mounted) return;
    setState(() => _rows = [for (final r in _rows) if (r['id'] != id) r]);
    await _load();
  }

  @override
  Widget build(BuildContext context) {
    if (_rows.isEmpty && _error == null) return const SizedBox.shrink();
    final retry = _rows.isEmpty && _error != null;
    return Column(
      key: const Key('allowances'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Padding(
          padding: EdgeInsets.only(top: Tokens.space2),
          child: Text(
            'Allowed for this routine',
            style: TextStyle(fontWeight: FontWeight.w600),
          ),
        ),
        if (_error != null)
          Row(
            children: [
              Expanded(
                child: Text(
                  _error!,
                  style: const TextStyle(color: Tokens.dangerText),
                ),
              ),
              if (retry)
                TextButton(onPressed: _load, child: const Text('Retry')),
            ],
          ),
        for (final r in _rows)
          Row(
            key: Key('allowance-${r['id']}'),
            children: [
              Expanded(child: Text('${r['words']}')),
              TextButton(
                onPressed: () => _remove('${r['id']}'),
                child: const Text('Remove'),
              ),
            ],
          ),
      ],
    );
  }
}
