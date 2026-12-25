import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../chat/cards/skip_chips.dart';
import '../chat/web_mark.dart';
import '../theme/tokens.dart';

typedef Json = Map<String, dynamic>;

/// One skipped change in My turn's "Recently blocked" section
/// (`GET /api/my-turn` `blocked`).
class BlockedRow {
  const BlockedRow(this.skip, this.line, this.to, {this.tainted = false});

  /// The skip as [SkipChips] needs it: `id`, `may_allow`, `can_do`, `rows`
  /// (what a skipped click would send) and `title`.
  final Json skip;
  final String line, to;
  final bool tainted;

  String get id => '${skip['id']}';
}

/// "Bot skipped: title · where", newest first; bots no longer on the
/// team are left out. A server without `blocked` gives none.
List<BlockedRow> parseBlocked(Object? data, Map<String, String> botNames) {
  final raw = data is Map ? data['blocked'] : null;
  if (raw is! List) return const [];
  final rows = [
    for (final r in raw)
      if (r is Map && botNames.containsKey(r['bot_id']))
        r.cast<String, dynamic>(),
  ]..sort((a, b) => '${b['created_at']}'.compareTo('${a['created_at']}'));
  return [
    for (final r in rows)
      BlockedRow(
        {
          'id': r['id'],
          'may_allow': r['may_allow'] == true,
          'can_do': r['can_do'] != false, // an older server has no can_do
          'rows': r['rows'] is List ? r['rows'] : const [],
          'title': r['title'],
        },
        _line(botNames[r['bot_id']]!, r),
        '/chat/${r['bot_id']}',
        tainted: r['tainted'] == true,
      ),
  ];
}

String _line(String bot, Json r) {
  final title = '${r['title'] ?? ''}'.isEmpty ? 'a change' : '${r['title']}';
  final where = '${r['where'] ?? ''}';
  return '$bot skipped: $title${where.isEmpty ? '' : ' · $where'}';
}

/// The "Recently blocked" section inside My turn; each row has its chips.
class RecentlyBlocked extends StatelessWidget {
  const RecentlyBlocked({
    super.key,
    required this.rows,
    required this.onChanged,
  });
  final List<BlockedRow> rows;
  final VoidCallback onChanged;

  @override
  Widget build(BuildContext context) {
    if (rows.isEmpty) return const SizedBox.shrink();
    return Column(
      key: const Key('recently-blocked'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Padding(
          padding: EdgeInsets.fromLTRB(
            Tokens.space4,
            Tokens.space2,
            Tokens.space4,
            Tokens.space1,
          ),
          child: Text(
            'Recently blocked',
            style: TextStyle(fontWeight: FontWeight.w600),
          ),
        ),
        for (final r in rows)
          Padding(
            key: Key('blocked-${r.id}'),
            padding: const EdgeInsets.fromLTRB(
              Tokens.space4,
              0,
              Tokens.space4,
              Tokens.space2,
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                InkWell(
                  onTap: () => context.push(r.to),
                  child: Row(
                    children: [
                      if (r.tainted) const WebMark(),
                      Flexible(
                        child: Text(
                          r.line,
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                    ],
                  ),
                ),
                SkipChips(
                  key: ValueKey('chips-${r.id}'),
                  skip: r.skip,
                  onChanged: onChanged,
                ),
              ],
            ),
          ),
      ],
    );
  }
}
