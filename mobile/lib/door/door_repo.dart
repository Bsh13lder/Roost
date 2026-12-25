import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../api/api_client.dart';
import '../api/api_error.dart';
import '../api/providers.dart';
import '../notify/notify_providers.dart';
import '../notify/stay_connected.dart';
import 'door_client.dart';
import 'door_identity.dart';
import 'door_paths.dart';

export 'door_paths.dart' show doorDevicesPath, doorPath;

/// The phone relay over the gateway (roost/gateway/routes/door.py): whether it is set up, your phones, adding
/// this one and removing it.

const doorUnread = "Roost couldn't read the phone relay's settings.";
const doorBadCertificate = "Roost sent a certificate this phone can't read. Try again.";

/// `GET /api/door`: the relay and the signed-in account's phones.
class DoorStatus {
  const DoorStatus({required this.configured, required this.relayUrl, required this.deviceIds});

  final bool configured;
  final String? relayUrl;
  final Set<String> deviceIds;
}

class DoorRepo {
  const DoorRepo(this._api);

  final ApiClient _api;

  /// A 503 from these routes carries a plain sentence of its own; show it instead of the general one.
  Future<T> _saying<T>(Future<T> Function() call) async {
    try {
      return await call();
    } on ApiException catch (e) {
      final body = e.body;
      final detail = body is Map ? body['detail'] : null;
      if (e.status == 503 && detail is String && detail.isNotEmpty) {
        throw ApiException(detail, status: 503);
      }
      rethrow;
    }
  }

  // Never trust the wire: anything but the door's own shape is said, not shown.
  Future<DoorStatus> status() async {
    final data = await _saying(() => _api.get(doorPath));
    final configured = data is Map ? data['configured'] : null;
    final devices = data is Map ? data['devices'] : null;
    if (data is! Map || configured is! bool || devices is! List) {
      throw const ApiException(doorUnread);
    }
    return DoorStatus(
      configured: configured,
      relayUrl: relayOrigin(data['relay_url']),
      deviceIds: {
        for (final d in devices)
          if (d is Map && d['id'] is String) d['id'] as String,
      },
    );
  }

  /// Adds this phone. The certificate is in this one answer and nowhere else; 409 says in a plain sentence
  /// that the relay isn't set up, or that the account is full. A certificate this phone can't use is taken
  /// off the gateway's list again.
  Future<DoorIdentity> addPhone() async {
    final data = await _saying(() => _api.post(doorDevicesPath));
    final identity = DoorIdentity.fromJson(data);
    if (identity != null && doorUsable(identity)) return identity;
    final id = data is Map ? data['id'] : null;
    if (id is String && id.isNotEmpty) {
      try {
        await remove(id);
      } on ApiException catch (e) {
        debugPrint('Roost could not take back a phone it added: $e');
      }
    }
    throw const ApiException(doorBadCertificate);
  }

  /// 204; 404 when it is already gone (or was never yours).
  Future<void> remove(String id) async =>
      _saying(() => _api.delete(doorDevicePath(id)));
}

final doorRepoProvider =
    Provider<DoorRepo>((ref) => DoorRepo(ref.watch(apiClientProvider)));

/// Adding and removing this phone: the gateway and the kept certificate, in the right order.
class DoorSetup {
  const DoorSetup(this._ref);

  final Ref _ref;

  DoorController get _door => _ref.read(doorProvider.notifier);

  /// The Stay connected service keeps its own copy: have it read again.
  void _tellService() => _ref.read(stayConnectedProvider).send(prefsChangedMessage);

  Future<void> add() async {
    await _door.keep(await _ref.read(doorRepoProvider).addPhone());
    _tellService();
  }

  /// The gateway first (by any road): only once it has dropped this phone is the certificate deleted here.
  /// A failed removal keeps it and throws.
  Future<void> remove() async {
    final identity = _ref.read(doorProvider);
    if (identity == null) return;
    try {
      await _ref.read(doorRepoProvider).remove(identity.id);
    } on ApiException catch (e) {
      if (e.status != 404) rethrow; // 404: the gateway no longer lists it
    }
    await _door.forget();
    _tellService();
  }

  /// Whether this Mac has the relay set up (a gateway with no door at all counts as not). On the way, a phone
  /// removed somewhere else has a certificate the door refuses: forget it. A list that cannot be read throws
  /// and forgets nothing.
  Future<bool> check() async {
    final identity = _ref.read(doorProvider);
    final DoorStatus status;
    try {
      status = await _ref.read(doorRepoProvider).status();
    } on ApiException catch (e) {
      if (e.status == 404) return false; // a gateway from before the door
      rethrow;
    }
    final kept = _ref.read(doorProvider);
    if (identity != null && kept?.id == identity.id && !status.deviceIds.contains(identity.id)) {
      await _door.forget();
      _tellService();
    }
    return status.configured;
  }
}

final doorSetupProvider = Provider<DoorSetup>(DoorSetup.new);
