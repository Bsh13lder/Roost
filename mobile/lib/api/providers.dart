import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../door/door_identity.dart';
import '../door/door_paths.dart';
import '../door/roads.dart';
import '../util/app_time.dart';
import 'api_client.dart';
import 'api_error.dart';
import 'reachability.dart';
import 'session_store.dart';

/// Overridden in tests with a [MemorySessionStore].
final sessionStoreProvider =
    Provider<SessionStore>((ref) => SecureSessionStore());

/// Overridden in tests with a fake adapter; null uses the real network.
final httpAdapterProvider = Provider<HttpClientAdapter?>((ref) => null);

class AuthState {
  const AuthState({
    this.ready = false,
    this.baseUrl = defaultGatewayUrl,
    this.token,
  });

  final bool ready;
  final String baseUrl;
  final String? token;

  bool get signedIn => token != null;

  AuthState copyWith({bool? ready, String? baseUrl, String? token}) =>
      AuthState(
        ready: ready ?? this.ready,
        baseUrl: baseUrl ?? this.baseUrl,
        token: token ?? this.token,
      );
}

class AuthController extends Notifier<AuthState> {
  @override
  AuthState build() {
    _load();
    return const AuthState();
  }

  Future<void> _load() async {
    final store = ref.read(sessionStoreProvider);
    final url = await store.readBaseUrl();
    final token = await store.readToken();
    // Known before the first request, so it can go by the private road.
    await ref.read(doorProvider.notifier).load();
    // The kept zone shows the right clock before Roost answers, or offline.
    setAppZone(await store.readTimezone());
    state = AuthState(
      ready: true,
      baseUrl: url ?? defaultGatewayUrl,
      token: token,
    );
  }

  /// The password goes to the gateway and nowhere else.
  Future<void> signIn(String baseUrl, String username, String password) async {
    final url = normaliseUrl(baseUrl);
    // A certificate is for the Mac it came from: another address, another Mac.
    if (url != state.baseUrl) {
      await _askOldGatewayToDropPhone();
      await ref.read(doorProvider.notifier).forget();
    }
    state = AuthState(ready: true, baseUrl: url);
    await ref.read(apiClientProvider).login(username, password);
    if (state.token == null) {
      throw const ApiException('Roost did not start a session. Try again.');
    }
    final store = ref.read(sessionStoreProvider);
    await store.writeBaseUrl(url);
    await store.writeToken(state.token);
  }

  void setToken(String token) => state = state.copyWith(token: token);

  Future<void> signOut() async {
    try {
      await ref.read(apiClientProvider).post('/api/auth/logout');
    } on ApiException {
      // Signing out locally matters more than telling the gateway.
    }
    // The offline tasks belong to this sign-in (O2).
    await ref.read(sessionStoreProvider).writeOfflineTasks(null);
    await expire();
  }

  /// A new gateway address (already checked): sign out of the old one and
  /// keep the new one, so the sign-in screen opens with it filled in.
  Future<void> changeGateway(String url) async {
    // The old Mac's certificate would lead the relay road back to the old Mac.
    // Dropped before the sign-out: only a signed-in phone may take itself off.
    await _askOldGatewayToDropPhone();
    await signOut();
    await ref.read(doorProvider.notifier).forget();
    await ref.read(sessionStoreProvider).writeBaseUrl(url);
    state = AuthState(ready: true, baseUrl: url);
  }

  /// Before a kept certificate is forgotten, the gateway it came from is asked
  /// to take this phone off its list, so the door there stops knowing it. Best
  /// effort: signed out, unreachable or refused, the caller forgets the
  /// certificate all the same.
  Future<void> _askOldGatewayToDropPhone() async {
    final identity = ref.read(doorProvider);
    if (identity == null || !state.signedIn) return;
    try {
      await ref
          .read(apiClientProvider)
          .delete(doorDevicePath(identity.id))
          .timeout(doorDropTimeout);
    } catch (e) {
      debugPrint('Roost could not take this phone off the old list: $e');
    }
  }

  /// The session is gone (401 or Sign out): back to the sign-in screen.
  Future<void> expire() async {
    await ref.read(sessionStoreProvider).writeToken(null);
    state = AuthState(ready: true, baseUrl: state.baseUrl);
  }
}

String normaliseUrl(String raw) {
  var url = raw.trim();
  if (url.isEmpty) return defaultGatewayUrl;
  if (!url.contains('://')) url = 'http://$url';
  while (url.endsWith('/')) {
    url = url.substring(0, url.length - 1);
  }
  return url;
}

final authProvider =
    NotifierProvider<AuthController, AuthState>(AuthController.new);

/// This phone's certificate for the private road, or null. Signing out keeps
/// it (the road is how you sign in again away from home); Remove and a new
/// gateway address delete it.
class DoorController extends Notifier<DoorIdentity?> {
  @override
  DoorIdentity? build() => null;

  Future<void> load() async =>
      state = await readDoorIdentity(ref.read(sessionStoreProvider));

  Future<void> keep(DoorIdentity identity) async {
    await writeDoorIdentity(ref.read(sessionStoreProvider), identity);
    state = identity;
  }

  Future<void> forget() async {
    await writeDoorIdentity(ref.read(sessionStoreProvider), null);
    state = null;
  }
}

final doorProvider =
    NotifierProvider<DoorController, DoorIdentity?>(DoorController.new);

/// The road that last answered; null until one has.
class RoadInUse extends Notifier<String?> {
  @override
  String? build() => null;

  void set(String road) => state = road;
}

final roadInUseProvider = NotifierProvider<RoadInUse, String?>(RoadInUse.new);

/// One memory of which road answers, shared by HTTP and the sockets.
final roadPickerProvider = Provider<RoadPicker>((ref) => RoadPicker(
    onChanged: (road) => ref.read(roadInUseProvider.notifier).set(road)));

/// Reads the road to start on now: the relay when this phone has its
/// certificate (unless it just failed), else the address you typed.
final roadReaderProvider = Provider<String Function()>((ref) => () {
      return ref.read(roadPickerProvider).current(roads(
          relayUrl: ref.read(doorProvider)?.relayUrl,
          tailscaleUrl: ref.read(authProvider).baseUrl));
    });

final apiClientProvider = Provider<ApiClient>((ref) {
  return ApiClient(
    connection: () {
      final s = ref.read(authProvider);
      return Connection(
          baseUrl: s.baseUrl,
          token: s.token,
          relayUrl: ref.read(doorProvider)?.relayUrl);
    },
    identity: () => ref.read(doorProvider),
    picker: ref.watch(roadPickerProvider),
    onUnauthorized: () => ref.read(authProvider.notifier).expire(),
    onSession: (token) => ref.read(authProvider.notifier).setToken(token),
    onUnreachable: () => ref.read(offlineProvider.notifier).markUnreachable(),
    onAnswered: () => ref.read(offlineProvider.notifier).markAnswered(),
    adapter: ref.watch(httpAdapterProvider),
  );
});
