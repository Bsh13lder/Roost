import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../api/api_client.dart';
import '../api/providers.dart';

const googlePath = '/api/google';

/// One connected Google account as the gateway lists it (roost/google/views.py). Never a code or a key.
class GoogleAccountRow {
  const GoogleAccountRow({
    required this.id,
    required this.name,
    required this.email,
    required this.gmail,
    required this.drive,
    required this.botIds,
    required this.expired,
    this.signInAgainInDays,
  });

  factory GoogleAccountRow.fromJson(Map<String, dynamic> j) => GoogleAccountRow(
        id: '${j['id']}',
        name: '${j['name'] ?? ''}',
        email: '${j['email'] ?? ''}',
        gmail: j['gmail'] == true,
        drive: j['drive'] == true,
        botIds: List.unmodifiable([
          if (j['bot_ids'] is List)
            for (final b in j['bot_ids'] as List) '$b',
        ]),
        expired: j['state'] == 'expired',
        signInAgainInDays: j['sign_in_again_in_days'] is num
            ? (j['sign_in_again_in_days'] as num).toInt()
            : null,
      );

  final String id, name, email;
  final bool gmail, drive, expired;
  final List<String> botIds;
  final int? signInAgainInDays;
}

/// A bot to pick in Which bots.
class BotChoice {
  const BotChoice(this.id, this.name);
  final String id, name;
}

/// Google accounts over the gateway. Each write goes once through the existing client, which never sends a write
/// again on another road.
class GoogleRepo {
  const GoogleRepo(this._api);

  final ApiClient _api;

  String _one(String id) => '$googlePath/accounts/${Uri.encodeComponent(id)}';

  Future<List<GoogleAccountRow>> accounts() async {
    final data = await _api.get(googlePath);
    final rows = data is Map ? data['accounts'] : null;
    return List.unmodifiable([
      if (rows is List)
        for (final r in rows)
          if (r is Map) GoogleAccountRow.fromJson(r.cast<String, dynamic>()),
    ]);
  }

  Future<List<BotChoice>> bots() async {
    final data = await _api.get('/api/bots');
    return List.unmodifiable([
      if (data is List)
        for (final b in data)
          if (b is Map) BotChoice('${b['id']}', '${b['name'] ?? ''}'),
    ]);
  }

  Future<void> setBots(String id, List<String> botIds) =>
      _api.patch(_one(id), {'bot_ids': botIds});

  Future<void> disconnect(String id) => _api.delete(_one(id));

  Future<void> undoMail(String messageId) => _api
      .post('/api/mail-activity/${Uri.encodeComponent(messageId)}/undo', {});
}

final googleRepoProvider =
    Provider<GoogleRepo>((ref) => GoogleRepo(ref.watch(apiClientProvider)));

final googleAccountsProvider = FutureProvider.autoDispose<List<GoogleAccountRow>>(
    (ref) => ref.watch(googleRepoProvider).accounts());

final googleBotsProvider = FutureProvider.autoDispose<List<BotChoice>>(
    (ref) => ref.watch(googleRepoProvider).bots());
