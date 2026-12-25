import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../api/api_client.dart';
import '../api/providers.dart';

typedef Json = Map<String, dynamic>;

List<Json> _rows(Object? v) => [
  for (final x in (v as List? ?? const [])) (x as Map).cast<String, dynamic>(),
];

/// A routine's skipped changes and its allowances over HTTP (the smart
/// reviewer; roost/gateway/routes/routine_review.py). The server's own
/// words come back as `text` and in an [ApiException]'s message.
class SkipsRepo {
  SkipsRepo(this._api);

  final ApiClient _api;

  static String _skip(String id) =>
      '/api/routine-skips/${Uri.encodeComponent(id)}';
  static String _allowances(String routineId) =>
      '/api/routines/${Uri.encodeComponent(routineId)}/allowances';

  /// The skips a Report or a skip line lists, in any state.
  Future<List<Json>> byIds(List<String> ids) async {
    if (ids.isEmpty) return const [];
    final query = Uri(queryParameters: {'ids': ids.join(',')}).query;
    return _rows(
      ((await _api.get('/api/routine-skips?$query')) as Map)['skips'],
    );
  }

  /// [action] is `do`, `allow` or `dismiss`. Answers the server's JSON
  /// (`skip`, and `text` for Do it); a 409 means it was answered already.
  Future<Json> act(String id, String action) async =>
      ((await _api.post('${_skip(id)}/$action', {})) as Map)
          .cast<String, dynamic>();

  Future<List<Json>> allowances(String routineId) async =>
      _rows(((await _api.get(_allowances(routineId))) as Map)['allowances']);

  Future<void> removeAllowance(String routineId, String id) =>
      _api.delete('${_allowances(routineId)}/${Uri.encodeComponent(id)}');
}

final skipsRepoProvider = Provider<SkipsRepo>(
  (ref) => SkipsRepo(ref.watch(apiClientProvider)),
);
