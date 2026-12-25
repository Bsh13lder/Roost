import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../api/api_client.dart';
import '../api/providers.dart';
import 'privacy_models.dart';

const privateNamesPath = '/api/privacy/names';
const suggestionsPath = '/api/privacy/suggestions';
const privacySettingsPath = '/api/privacy/settings';

List<T> _rows<T>(Object? data, T Function(Map<String, dynamic>) make) => data is! List
    ? const []
    : List.unmodifiable([
        for (final row in data)
          if (row is Map) make(row.cast<String, dynamic>()),
      ]);

/// Private names over the gateway (roost/gateway/routes/privacy.py). Names
/// are only ever sent in a request body and are never kept on the phone.
class PrivacyRepo {
  const PrivacyRepo(this._api);

  final ApiClient _api;

  String _one(String id) => '$privateNamesPath/${Uri.encodeComponent(id)}';

  Future<List<PrivateName>> list() async =>
      _rows(await _api.get(privateNamesPath), PrivateName.fromJson);

  Future<PrivateName> add(
    String kind,
    String name,
    List<String> variants, {
    String note = '',
  }) async => PrivateName.fromJson(
    ((await _api.post(privateNamesPath, {
              'kind': kind,
              'name': name,
              'variants': variants,
              if (note.isNotEmpty) 'note': note,
            }))
            as Map)
        .cast<String, dynamic>(),
  );

  Future<PrivateName> edit(
    String id,
    String kind,
    String name,
    List<String> variants, {
    String note = '',
  }) async => PrivateName.fromJson(
    ((await _api.patch(_one(id), {'kind': kind, 'name': name, 'variants': variants, 'note': note}))
            as Map)
        .cast<String, dynamic>(),
  );

  String _suggestion(String id, String action) =>
      '$suggestionsPath/${Uri.encodeComponent(id)}/$action';

  Future<List<NameSuggestion>> suggestions() async =>
      _rows(await _api.get(suggestionsPath), NameSuggestion.fromJson);

  Future<PrivateName> hideSuggestion(String id, String note) async => PrivateName.fromJson(
    ((await _api.post(_suggestion(id, 'hide'), note.isEmpty ? <String, dynamic>{} : {'note': note}))
            as Map)
        .cast<String, dynamic>(),
  );

  Future<void> dismissSuggestion(String id) =>
      _api.post(_suggestion(id, 'dismiss'), <String, dynamic>{});

  Future<void> delete(String id) => _api.delete(_one(id));

  Future<PrivacySettings> settings() async => PrivacySettings.fromJson(
    ((await _api.get(privacySettingsPath)) as Map).cast<String, dynamic>(),
  );

  Future<PrivacySettings> setFindNames(bool on) async => PrivacySettings.fromJson(
    ((await _api.put(privacySettingsPath, {'find_names': on})) as Map).cast<String, dynamic>(),
  );

  Future<List<HiddenRow>> hidden(String threadId) async => _rows(
    await _api.get('/api/threads/${Uri.encodeComponent(threadId)}/hidden'),
    HiddenRow.fromJson,
  );
}

final privacyRepoProvider = Provider<PrivacyRepo>(
  (ref) => PrivacyRepo(ref.watch(apiClientProvider)),
);

/// Your private names from the server; invalidate after a change.
final privateNamesProvider = FutureProvider.autoDispose<List<PrivateName>>(
  (ref) => ref.watch(privacyRepoProvider).list(),
);

/// Names the finder suggests; invalidate after Hide or Don't hide.
final nameSuggestionsProvider = FutureProvider.autoDispose<List<NameSuggestion>>(
  (ref) => ref.watch(privacyRepoProvider).suggestions(),
);
