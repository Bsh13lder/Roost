// ignore_for_file: depend_on_referenced_packages
import 'dart:convert';
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:fake_async/fake_async.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/api_client.dart';
import 'package:roost_mobile/api/api_error.dart';
import 'package:roost_mobile/api/providers.dart';
import 'package:roost_mobile/api/session_store.dart';
import 'package:roost_mobile/door/door_client.dart';
import 'package:roost_mobile/door/door_identity.dart';
import 'package:roost_mobile/door/door_repo.dart';
import 'package:roost_mobile/door/roads.dart';
import 'package:roost_mobile/features/settings/connection_tile.dart';
import 'package:roost_mobile/live/live_connection.dart';
import 'package:roost_mobile/notify/alert_pump.dart';
import 'package:roost_mobile/notify/notify_prefs.dart';

import 'fake_adapter.dart';
import 'fake_socket.dart';
import 'live_reach_test.dart' show until;
import 'notify/alert_pump_test.dart' show RecordingPresenter;

// The phone's private road (docs/plans/2026-12-11-roost-phone-relay.md, Task 6). The addresses are made up; the
// certificate under test/fixtures/door/ was made from a temp dir by roost.door.certs and is nobody's.

const relay = 'https://relay.example.net:8443';
const typed = 'https://mac.example.ts.net';
const usb = 'http://127.0.0.1:18800';
const fixtures = 'test/fixtures/door';

DoorIdentity fixtureIdentity({String relayUrl = relay}) => DoorIdentity(
      id: 'dev1',
      label: 'Phone · 11 Dec',
      p12: File('$fixtures/device.p12').readAsBytesSync(),
      password: File('$fixtures/password.txt').readAsStringSync(),
      caPem: File('$fixtures/ca.pem').readAsStringSync(),
      relayUrl: relayUrl,
    );

Map<String, Object?> newDeviceJson() {
  final id = fixtureIdentity();
  return {
    'id': id.id,
    'label': id.label,
    'p12': base64Encode(id.p12),
    'password': id.password,
    'ca_pem': id.caPem,
    'relay_url': id.relayUrl,
  };
}

/// Answers like the gateway, except that every host in [down] refuses the connection.
class RoadsAdapter extends FakeAdapter {
  RoadsAdapter(super.handler, {Set<String>? down}) : down = down ?? {};

  final Set<String> down;

  @override
  Future<ResponseBody> fetch(RequestOptions options,
      Stream<List<int>>? requestStream, Future<void>? cancelFuture) async {
    if (down.contains(options.uri.host)) {
      requests.add(options);
      // As dio reports a refused connection: raised while opening, before any byte went out.
      throw DioException.connectionError(
          requestOptions: options,
          reason: 'Connection refused',
          error: const SocketException('Connection refused'));
    }
    return super.fetch(options, requestStream, cancelFuture);
  }

  List<String> get origins =>
      [for (final r in requests) r.uri.origin];
}

/// The relay takes the request and closes before any answer (as dio reports it); the typed address answers.
class _CutAdapter extends RoadsAdapter {
  _CutAdapter() : super((_) => FakeAdapter.json(['ok']));

  @override
  Future<ResponseBody> fetch(RequestOptions options,
      Stream<List<int>>? requestStream, Future<void>? cancelFuture) async {
    if (options.uri.host != 'relay.example.net') {
      return super.fetch(options, requestStream, cancelFuture);
    }
    requests.add(options);
    throw DioException.connectionError(
        requestOptions: options,
        reason: 'closed',
        error: const HttpException('Connection closed before full header was received'));
  }
}

Future<ProviderContainer> pumpTile(WidgetTester tester, MemorySessionStore store,
    FakeAdapter adapter) async {
  final container = ProviderContainer(overrides: [
    sessionStoreProvider.overrideWithValue(store),
    httpAdapterProvider.overrideWithValue(adapter),
  ]);
  addTearDown(container.dispose);
  await tester.pumpWidget(UncontrolledProviderScope(
    container: container,
    child: const MaterialApp(
        home: Scaffold(body: SingleChildScrollView(child: ConnectionGroup()))),
  ));
  await tester.pumpAndSettle();
  return container;
}

MemorySessionStore signedIn([String url = usb]) => MemorySessionStore()
  ..url = url
  ..token = 'tok';

Future<MemorySessionStore> withIdentity([String url = usb]) async {
  final store = signedIn(url);
  await writeDoorIdentity(store, fixtureIdentity());
  return store;
}

const _add = Key('connection-add');
const _remove = Key('connection-remove');
const _road = Key('connection-road');

String _text(WidgetTester tester, Key key) =>
    tester.widget<Text>(find.byKey(key)).data!;

void main() {
  group('roads', () {
    test('roads puts the relay first and keeps the typed address', () {
      expect(roads(relayUrl: relay, tailscaleUrl: typed), [relay, typed]);
      expect(roads(relayUrl: null, tailscaleUrl: typed), [typed]);
      expect(roads(relayUrl: typed, tailscaleUrl: typed), [typed]);
    });

    test('the picker remembers the road that answered and tries the relay again after a while', () {
      var now = DateTime.utc(2026, 12, 11, 10);
      final seen = <String>[];
      final picker = RoadPicker(now: () => now, onChanged: seen.add);
      const all = [relay, typed];
      expect(picker.current(all), relay);
      expect(picker.order(all), [relay, typed]);

      picker.answered(typed, all);
      expect(picker.current(all), typed);
      expect(picker.order(all), [typed, relay]);
      now = now.add(doorRetryAfter - const Duration(seconds: 1));
      picker.answered(typed, all); // a later answer does not push the retry back
      expect(picker.current(all), typed);
      now = now.add(const Duration(seconds: 1));
      expect(picker.current(all), relay);

      picker.answered(relay, all);
      expect(picker.current(all), relay);
      expect(seen, [typed, relay]);
    });

    test('a road that is gone from the list is forgotten, and a new relay is tried at once', () {
      final picker = RoadPicker();
      picker.answered(typed, const [typed]);
      expect(picker.current(const [relay, typed]), relay);
      picker.answered(relay, const [relay, typed]);
      expect(picker.current(const [typed]), typed);
    });

    test('each road has a plain name', () {
      expect(roadName(relay, relayUrl: relay), 'Private road');
      expect(roadName(typed, relayUrl: relay), 'Tailscale');
      expect(roadName(usb, relayUrl: null), 'This phone by USB');
      expect(roadName('http://localhost:18800', relayUrl: null), 'This phone by USB');
    });
  });

  group('the identity', () {
    test('the identity round-trips through secure storage and Remove deletes it', () async {
      FlutterSecureStorage.setMockInitialValues({});
      final store = SecureSessionStore();
      expect(await readDoorIdentity(store), isNull);

      await writeDoorIdentity(store, fixtureIdentity());
      final kept = (await const FlutterSecureStorage().readAll()).keys;
      expect(kept, [doorIdentityKey], reason: 'one key holds it all');
      final back = await readDoorIdentity(store);
      expect(back!.id, 'dev1');
      expect(back.label, 'Phone · 11 Dec');
      expect(back.p12, fixtureIdentity().p12);
      expect(back.password, fixtureIdentity().password);
      expect(back.caPem, fixtureIdentity().caPem);
      expect(back.relayUrl, relay);

      await writeDoorIdentity(store, null);
      expect(await readDoorIdentity(store), isNull);
      expect(await const FlutterSecureStorage().readAll(), isEmpty);
    });

    test('a kept identity that is broken reads as none', () async {
      for (final bad in [
        'not json',
        '[]',
        jsonEncode({'id': 'x'}),
        jsonEncode({...fixtureIdentity().toJson(), 'p12': '***'}),
        jsonEncode({...fixtureIdentity().toJson(), 'relay_url': 'http://relay.example.net'}),
        jsonEncode({...fixtureIdentity().toJson(), 'relay_url': 'https://relay.example.net/path'}),
      ]) {
        final store = MemorySessionStore()..doorIdentity = bad;
        expect(await readDoorIdentity(store), isNull, reason: bad);
      }
    });

    test("Dart reads the gateway's PKCS#12 and trusts only its CA", () {
      expect(doorContext(null), isNull);
      expect(doorContext(fixtureIdentity()), isA<SecurityContext>());
      expect(doorUsable(fixtureIdentity()), isTrue);
      final broken = DoorIdentity(
          id: 'x', label: 'x', p12: utf8.encode('nope'), password: 'pw', caPem: 'nope', relayUrl: relay);
      expect(doorUsable(broken), isFalse);
      expect(doorContext(broken), isA<SecurityContext>(), reason: 'never the public roots');
    });

    test('the certificate goes only to the relay', () {
      final id = fixtureIdentity();
      expect(onDoor(Uri.parse('$relay/api/bots'), id), isTrue);
      expect(onDoor(Uri.parse('wss://relay.example.net:8443/api/events'), id), isTrue);
      expect(onDoor(Uri.parse('https://relay.example.net/api/bots'), id), isFalse);
      expect(onDoor(Uri.parse('$typed/api/bots'), id), isFalse);
      expect(onDoor(Uri.parse('$relay/api/bots'), null), isFalse);
    });
  });

  group('the client on two roads', () {
    late int unreachable;
    late int answered;
    var now = DateTime.utc(2026, 12, 11, 10);

    ApiClient client(RoadsAdapter adapter, {String? relayUrl = relay, String token = 'tok'}) {
      unreachable = 0;
      answered = 0;
      now = DateTime.utc(2026, 12, 11, 10);
      return ApiClient(
        connection: () => Connection(baseUrl: typed, token: token, relayUrl: relayUrl),
        onUnauthorized: () {},
        onUnreachable: () => unreachable++,
        onAnswered: () => answered++,
        picker: RoadPicker(now: () => now),
        adapter: adapter,
      );
    }

    test('an unreachable relay falls back to the next road within one request', () async {
      final adapter = RoadsAdapter((_) => FakeAdapter.json(['ok']), down: {'relay.example.net'});
      final api = client(adapter);
      expect(await api.get('/api/bots'), ['ok']);
      expect(adapter.origins, [relay, typed]);
      expect((unreachable, answered), (0, 1), reason: 'never the offline screen');

      // The road that answered is remembered: no second wait on the relay.
      await api.post('/api/x', {'a': 1});
      expect(adapter.origins, [relay, typed, typed]);

      // After a while the relay gets another try, and wins once it is back.
      now = now.add(doorRetryAfter);
      adapter.down.clear();
      await api.get('/api/bots');
      await api.get('/api/bots');
      expect(adapter.origins.sublist(3), [relay, relay]);
    });

    test('the Origin header follows the road', () async {
      final adapter = RoadsAdapter((_) => FakeAdapter.json([]));
      final api = client(adapter);
      await api.get('/api/bots');
      expect(adapter.requests.last.headers['Origin'], relay);
      expect(adapter.requests.last.headers['Cookie'], 'roost_session=tok');
      expect(adapter.requests.last.uri.toString(), '$relay/api/bots');

      adapter.down.add('relay.example.net');
      await api.get('/api/bots');
      expect(adapter.requests.last.headers['Origin'], typed);
      expect(adapter.requests.last.headers['Cookie'], 'roost_session=tok', reason: 'one session on every road');
      expect(adapter.requests.last.uri.toString(), '$typed/api/bots');
    });

    test('with no certificate there is one road, the typed address', () async {
      final adapter = RoadsAdapter((_) => FakeAdapter.json([]), down: {'mac.example.ts.net'});
      final api = client(adapter, relayUrl: null);
      await expectLater(api.get('/api/bots'), throwsA(isA<ApiException>()));
      expect(adapter.origins, [typed]);
      expect(unreachable, 1);
    });

    test('offline is only when every road is unreachable', () async {
      final adapter =
          RoadsAdapter((_) => FakeAdapter.json([]), down: {'relay.example.net', 'mac.example.ts.net'});
      final api = client(adapter);
      await expectLater(
          api.get('/api/bots'),
          throwsA(isA<ApiException>().having((e) => e.message, 'message', unreachableMessage)));
      expect(adapter.origins, [relay, typed]);
      expect((unreachable, answered), (1, 0));
    });

    test('the typed road failing falls back to the relay too', () async {
      final adapter = RoadsAdapter((_) => FakeAdapter.json([]), down: {'relay.example.net'});
      final api = client(adapter);
      await api.get('/api/bots'); // remembered: typed
      adapter.down
        ..clear()
        ..add('mac.example.ts.net');
      await api.get('/api/bots');
      expect(adapter.origins, [relay, typed, typed, relay]);
      expect(unreachable, 0);
    });

    test('an answer the gateway sent (a 500, a 409) is never retried on another road', () async {
      for (final status in [409, 500]) {
        final adapter = RoadsAdapter((_) => FakeAdapter.json({'detail': 'no'}, status: status));
        final api = client(adapter);
        await expectLater(api.post('/api/x'), throwsA(isA<ApiException>()));
        expect(adapter.origins, [relay], reason: '$status');
      }
    });

    test('a bytes upload and a login fall back as well', () async {
      final adapter = RoadsAdapter((_) => FakeAdapter.json({'ok': true}), down: {'relay.example.net'});
      final api = client(adapter);
      expect(await api.postBytes('/api/up', utf8.encode('abc'), 'image/jpeg'), {'ok': true});
      expect(adapter.origins, [relay, typed]);

      final fresh = RoadsAdapter((_) => FakeAdapter.json({'id': '1'}), down: {'relay.example.net'});
      await client(fresh).login('me', 'pw');
      expect(fresh.origins, [relay, typed]);
    });

    test('which errors mean "this road failed"', () {
      final get = RequestOptions(path: '/x', method: 'GET');
      final post = RequestOptions(path: '/x', method: 'POST');
      const refused = SocketException('refused');
      const closed = HttpException('Connection closed before full header was received');
      DioException cut(RequestOptions o) =>
          DioException(requestOptions: o, error: const HttpException('Connection reset by peer'));

      // Nothing went out: any request may go again.
      for (final o in [get, post]) {
        expect(roadFailed(DioException.connectionError(requestOptions: o, reason: 'x', error: refused)), isTrue);
        expect(roadFailed(DioException.connectionTimeout(requestOptions: o, timeout: Duration.zero)), isTrue);
      }
      // The connection closed after the body was sent: a read asks again, a write never.
      expect(roadFailed(DioException.connectionError(requestOptions: post, reason: 'x', error: closed)), isFalse);
      expect(roadFailed(DioException.connectionError(requestOptions: get, reason: 'x', error: closed)), isTrue);
      expect(roadFailed(DioException.connectionError(requestOptions: post, reason: 'x')), isFalse);
      // A socket that broke while sending.
      expect(roadFailed(DioException(requestOptions: post, error: const SocketException('reset'))), isFalse);
      expect(roadFailed(DioException(requestOptions: get, error: const SocketException('reset'))), isTrue);
      // A door that cuts a certificate it no longer knows.
      expect(roadFailed(cut(get)), isTrue);
      expect(roadFailed(cut(post)), isFalse);
      for (final method in ['PUT', 'PATCH', 'DELETE']) {
        final o = RequestOptions(path: '/x', method: method);
        expect(roadFailed(DioException.connectionError(requestOptions: o, reason: 'x', error: closed)), isFalse,
            reason: method);
        expect(roadFailed(DioException.connectionError(requestOptions: o, reason: 'x', error: refused)), isTrue,
            reason: method);
      }
      expect(roadFailed(DioException.receiveTimeout(requestOptions: get, timeout: Duration.zero)), isFalse);
      // A TLS handshake that never finished: no HTTP byte was written, so even a write may go again.
      const noHandshake = HandshakeException('Connection terminated during handshake');
      for (final o in [get, post]) {
        expect(roadFailed(DioException(requestOptions: o, error: noHandshake)), isTrue, reason: o.method);
        expect(roadFailed(DioException.connectionError(requestOptions: o, reason: 'x', error: noHandshake)), isTrue,
            reason: o.method);
      }
      // Any other TLS trouble can come after the request was written: a write stays put.
      expect(roadFailed(DioException(requestOptions: post, error: const TlsException('bad record'))), isFalse);
    });

    test('a write that may have arrived is sent once, and is not called offline while a road is left', () async {
      for (final method in ['POST', 'PUT', 'PATCH', 'DELETE']) {
        final adapter = _CutAdapter();
        final api = client(adapter);
        final call = switch (method) {
          'POST' => api.post('/api/x', {'a': 1}),
          'PUT' => api.put('/api/x', {'a': 1}),
          'PATCH' => api.patch('/api/x', {'a': 1}),
          _ => api.delete('/api/x'),
        };
        await expectLater(call, throwsA(isA<ApiException>()), reason: method);
        expect(adapter.origins, [relay], reason: '$method went out once');
        expect(unreachable, 1, reason: 'no answer, and no other road is tried');
      }
      // A read cut the same way does go on.
      final adapter = _CutAdapter();
      expect(await client(adapter).get('/api/x'), ['ok']);
      expect(adapter.origins, [relay, typed]);
      expect(unreachable, 0);
    });
  });

  group('the door over the gateway', () {
    DoorRepo repo(FakeAdapter adapter) => DoorRepo(ApiClient(
          connection: () => const Connection(baseUrl: usb, token: 't'),
          onUnauthorized: () {},
          adapter: adapter,
        ));

    test('reads whether the relay is set up and your phones', () async {
      final adapter = FakeAdapter((_) => FakeAdapter.json({
            'configured': true,
            'relay_url': relay,
            'devices': [
              {'id': 'dev1', 'label': 'Phone · 11 Dec', 'created_at': '2026-12-11T10:00:00+00:00'},
              'junk',
            ],
          }));
      final status = await repo(adapter).status();
      expect(status.configured, isTrue);
      expect(status.relayUrl, relay);
      expect(status.deviceIds, {'dev1'});
      expect(adapter.requests.single.path, doorPath);
    });

    test('an answer that is not the door is said, not shown', () async {
      final r = repo(FakeAdapter((_) => FakeAdapter.json({'configured': 'yes'})));
      await expectLater(
          r.status(), throwsA(isA<ApiException>().having((e) => e.message, 'm', doorUnread)));
    });

    test('adding a phone returns its identity, and a broken answer is refused', () async {
      final ok = FakeAdapter((_) => FakeAdapter.json(newDeviceJson(), status: 201));
      final id = await repo(ok).addPhone();
      expect((id.id, id.label, id.relayUrl), ('dev1', 'Phone · 11 Dec', relay));
      expect(id.p12, fixtureIdentity().p12);
      expect((ok.requests.single.method, ok.requests.single.path), ('POST', doorDevicesPath));

      for (final bad in [
        {...newDeviceJson(), 'p12': '!!'},
        {...newDeviceJson(), 'relay_url': 'http://relay.example.net:8443'},
        {...newDeviceJson()}..remove('password'),
      ]) {
        final r = repo(FakeAdapter((_) => FakeAdapter.json(bad, status: 201)));
        await expectLater(
            r.addPhone(), throwsA(isA<ApiException>().having((e) => e.message, 'm', doorBadCertificate)));
      }
    });

    test("a 503 shows the server's sentence", () async {
      const sentence = "Roost couldn't make this phone's certificate. Run the relay setup again.";
      final r = repo(FakeAdapter((_) => FakeAdapter.json({'detail': sentence}, status: 503)));
      await expectLater(
          r.addPhone(), throwsA(isA<ApiException>().having((e) => e.message, 'm', sentence)));
    });
  });

  group('Settings → Connection', () {
    testWidgets('Add this phone shows the 409 sentence', (tester) async {
      const sentence = "The phone relay isn't set up on this Mac yet.";
      final adapter = FakeAdapter((o) => o.path == doorDevicesPath
          ? FakeAdapter.json({'detail': sentence}, status: 409)
          : FakeAdapter.json({'configured': true, 'relay_url': relay, 'devices': <Object>[]}));
      final store = signedIn();
      await pumpTile(tester, store, adapter);
      expect(find.text('Connection'), findsOneWidget);
      expect(find.text('Add this phone'), findsOneWidget);

      await tester.tap(find.byKey(_add));
      await tester.pumpAndSettle();
      expect(find.text(sentence), findsOneWidget);
      expect(store.doorIdentity, isNull);
      expect(find.byKey(_add), findsOneWidget);
    });

    testWidgets('Add this phone keeps the certificate and shows the road on', (tester) async {
      final adapter = FakeAdapter((o) => o.path == doorDevicesPath
          ? FakeAdapter.json(newDeviceJson(), status: 201)
          : FakeAdapter.json({
              'configured': true,
              'relay_url': relay,
              'devices': [
                {'id': 'dev1', 'label': 'Phone · 11 Dec', 'created_at': 'x'},
              ],
            }));
      final store = signedIn();
      final c = await pumpTile(tester, store, adapter);
      expect(_text(tester, _road), 'This phone by USB');

      await tester.tap(find.byKey(_add));
      await tester.pumpAndSettle();
      expect(find.text('Private road: On · Phone · 11 Dec'), findsOneWidget);
      expect(find.byKey(_add), findsNothing);
      expect(find.byKey(_remove), findsOneWidget);
      expect((await readDoorIdentity(store))!.id, 'dev1');
      expect(c.read(doorProvider)!.relayUrl, relay);

      // The next request goes by the relay, and the line says so once it answered.
      await tester.runAsync(() => c.read(apiClientProvider).get('/api/door'));
      await tester.pumpAndSettle();
      expect(adapter.requests.last.uri.origin, relay);
      expect(_text(tester, _road), 'Private road');
    });

    testWidgets('a Mac with no relay shows one quiet line and no Add this phone', (tester) async {
      final adapter = FakeAdapter(
          (_) => FakeAdapter.json({'configured': false, 'relay_url': null, 'devices': <Object>[]}));
      await pumpTile(tester, signedIn(), adapter);
      expect(find.byKey(_add), findsNothing);
      expect(find.text("The private road isn't set up on this Mac."), findsOneWidget);
      expect(adapter.requests.where((r) => r.path == doorPath), hasLength(1));
    });

    testWidgets('a gateway that has no door at all (404) reads as not set up', (tester) async {
      final adapter = FakeAdapter((_) => FakeAdapter.json({'detail': 'Not Found'}, status: 404));
      await pumpTile(tester, signedIn(), adapter);
      expect(find.byKey(_add), findsNothing);
      expect(find.text("The private road isn't set up on this Mac."), findsOneWidget);
    });

    testWidgets('until the Mac has answered there is neither Add this phone nor the line', (tester) async {
      final adapter = FakeAdapter((_) => FakeAdapter.json({'detail': 'x'}, status: 503));
      await pumpTile(tester, signedIn(), adapter);
      expect(find.byKey(_add), findsNothing);
      expect(find.text("The private road isn't set up on this Mac."), findsNothing);
    });

    testWidgets('signed out there is no Add this phone', (tester) async {
      await pumpTile(tester, MemorySessionStore()..url = typed, FakeAdapter((_) => FakeAdapter.json({})));
      expect(find.byKey(_add), findsNothing);
      expect(_text(tester, _road), 'Tailscale');
    });

    testWidgets('Remove tells the gateway first, then forgets the certificate', (tester) async {
      final adapter = FakeAdapter((o) => o.method == 'DELETE'
          ? FakeAdapter.json(null, status: 204)
          : FakeAdapter.json({
              'configured': true,
              'relay_url': relay,
              'devices': [
                {'id': 'dev1', 'label': 'Phone · 11 Dec', 'created_at': 'x'},
              ],
            }));
      final store = await withIdentity();
      final c = await pumpTile(tester, store, adapter);
      expect(find.text('Private road: On · Phone · 11 Dec'), findsOneWidget);

      await tester.tap(find.byKey(_remove));
      await tester.pumpAndSettle();
      final delete = adapter.requests.lastWhere((r) => r.method == 'DELETE');
      expect(delete.path, '$doorDevicesPath/dev1');
      expect(delete.headers['Origin'], relay);
      expect(store.doorIdentity, isNull);
      expect(c.read(doorProvider), isNull);
      expect(find.byKey(_add), findsOneWidget);
    });

    testWidgets('a Remove the gateway did not take keeps the certificate and says why', (tester) async {
      final adapter = FakeAdapter((o) => o.method == 'DELETE'
          ? FakeAdapter.json({'detail': 'boom'}, status: 500)
          : FakeAdapter.json({
              'configured': true,
              'relay_url': relay,
              'devices': [
                {'id': 'dev1', 'label': 'Phone · 11 Dec', 'created_at': 'x'},
              ],
            }));
      final store = await withIdentity();
      await pumpTile(tester, store, adapter);
      await tester.tap(find.byKey(_remove));
      await tester.pumpAndSettle();
      expect(find.text('Roost had a problem. Try again.'), findsOneWidget);
      expect(store.doorIdentity, isNotNull);
      expect(find.byKey(_remove), findsOneWidget);
    });

    testWidgets('a phone removed somewhere else is forgotten here', (tester) async {
      final adapter = FakeAdapter(
          (_) => FakeAdapter.json({'configured': true, 'relay_url': relay, 'devices': <Object>[]}));
      final store = await withIdentity();
      await pumpTile(tester, store, adapter);
      expect(store.doorIdentity, isNull);
      expect(find.byKey(_add), findsOneWidget);
    });

    testWidgets('a list that could not be read forgets nothing', (tester) async {
      final adapter = FakeAdapter((_) => FakeAdapter.json({'detail': 'x'}, status: 503));
      final store = await withIdentity();
      await pumpTile(tester, store, adapter);
      expect(store.doorIdentity, isNotNull);
      expect(find.byKey(_remove), findsOneWidget);
    });
  });

  group('a new gateway', () {
    test('changing the gateway address forgets the old certificate', () async {
      final store = await withIdentity();
      final c = ProviderContainer(overrides: [
        sessionStoreProvider.overrideWithValue(store),
        httpAdapterProvider.overrideWithValue(FakeAdapter((_) => FakeAdapter.json({}))),
      ]);
      addTearDown(c.dispose);
      c.listen(authProvider, (_, _) {});
      await until(() => c.read(authProvider).ready);
      expect(c.read(doorProvider), isNotNull);

      await c.read(authProvider.notifier).changeGateway(typed);
      expect(c.read(doorProvider), isNull);
      expect(store.doorIdentity, isNull);
    });

    test('the old gateway is asked to drop this phone first, while still signed in', () async {
      final adapter = FakeAdapter((_) => FakeAdapter.json({}));
      final store = await withIdentity();
      final c = ProviderContainer(overrides: [
        sessionStoreProvider.overrideWithValue(store),
        httpAdapterProvider.overrideWithValue(adapter),
      ]);
      addTearDown(c.dispose);
      c.listen(authProvider, (_, _) {});
      await until(() => c.read(authProvider).ready);

      await c.read(authProvider.notifier).changeGateway(typed);
      final calls = [for (final r in adapter.requests) '${r.method} ${r.uri.origin}${r.path}'];
      expect(calls, ['DELETE $relay$doorDevicesPath/dev1', 'POST $relay/api/auth/logout']);
      expect(adapter.requests.first.headers['Cookie'], 'roost_session=tok');
      expect(store.doorIdentity, isNull);
    });

    test('an old gateway that will not drop the phone does not keep the certificate here', () async {
      final adapter = RoadsAdapter((o) => FakeAdapter.json({'detail': 'boom'}, status: 500),
          down: {'relay.example.net', '127.0.0.1'});
      final store = await withIdentity();
      final c = ProviderContainer(overrides: [
        sessionStoreProvider.overrideWithValue(store),
        httpAdapterProvider.overrideWithValue(adapter),
      ]);
      addTearDown(c.dispose);
      c.listen(authProvider, (_, _) {});
      await until(() => c.read(authProvider).ready);

      await c.read(authProvider.notifier).changeGateway(typed);
      expect(adapter.requests.any((r) => r.method == 'DELETE'), isTrue);
      expect(c.read(doorProvider), isNull);
      expect(store.doorIdentity, isNull);
      expect(c.read(authProvider).baseUrl, typed);
    });

    test('signing in to another address drops the phone there when still signed in, and forgets it', () async {
      final adapter = FakeAdapter((o) => o.path == '/api/auth/login'
          ? FakeAdapter.json({}, headers: {
              'set-cookie': ['roost_session=new; Path=/'],
            })
          : FakeAdapter.json({}));
      final store = await withIdentity();
      final c = ProviderContainer(overrides: [
        sessionStoreProvider.overrideWithValue(store),
        httpAdapterProvider.overrideWithValue(adapter),
      ]);
      addTearDown(c.dispose);
      c.listen(authProvider, (_, _) {});
      await until(() => c.read(authProvider).ready);

      await c.read(authProvider.notifier).signIn(typed, 'alice', 'pw');
      final calls = [for (final r in adapter.requests) '${r.method} ${r.uri.origin}${r.path}'];
      expect(calls, ['DELETE $relay$doorDevicesPath/dev1', 'POST $typed/api/auth/login']);
      expect(store.doorIdentity, isNull);
    });

    test('signed out, a new address only forgets the certificate: nothing is asked of the old gateway', () async {
      final adapter = FakeAdapter((o) => o.path == '/api/auth/login'
          ? FakeAdapter.json({}, headers: {
              'set-cookie': ['roost_session=new; Path=/'],
            })
          : FakeAdapter.json({}));
      final store = MemorySessionStore()..url = usb;
      await writeDoorIdentity(store, fixtureIdentity());
      final c = ProviderContainer(overrides: [
        sessionStoreProvider.overrideWithValue(store),
        httpAdapterProvider.overrideWithValue(adapter),
      ]);
      addTearDown(c.dispose);
      c.listen(authProvider, (_, _) {});
      await until(() => c.read(authProvider).ready);

      await c.read(authProvider.notifier).signIn(typed, 'alice', 'pw');
      expect(adapter.requests.where((r) => r.method == 'DELETE'), isEmpty);
      expect(store.doorIdentity, isNull);
    });

    test('signing out keeps the certificate: the road is how you sign in again', () async {
      final store = await withIdentity();
      final c = ProviderContainer(overrides: [
        sessionStoreProvider.overrideWithValue(store),
        httpAdapterProvider.overrideWithValue(FakeAdapter((_) => FakeAdapter.json({}))),
      ]);
      addTearDown(c.dispose);
      c.listen(authProvider, (_, _) {});
      await until(() => c.read(authProvider).ready);
      await c.read(authProvider.notifier).signOut();
      expect(c.read(doorProvider), isNotNull);
      expect(store.doorIdentity, isNotNull);
    });
  });

  group('sockets', () {
    test('the events socket opens on the road in use, with its Origin', () async {
      final opened = <(Uri, Map<String, String>)>[];
      final store = await withIdentity(typed);
      final c = ProviderContainer(overrides: [
        sessionStoreProvider.overrideWithValue(store),
        httpAdapterProvider.overrideWithValue(FakeAdapter((_) => FakeAdapter.json({}))),
        socketOpenerProvider.overrideWithValue((uri, headers) {
          opened.add((uri, headers));
          return FakeSocket();
        }),
      ]);
      addTearDown(c.dispose);
      c.listen(liveProvider, (_, _) {});
      await until(() => opened.isNotEmpty);
      final (uri, headers) = opened.single;
      expect(uri.toString(), 'wss://relay.example.net:8443/api/events');
      expect(headers['Origin'], relay);
      expect(headers['Cookie'], 'roost_session=tok');
    });

    group('Stay connected', () {
      late List<FakeSocket> sockets;
      late List<(Uri, Map<String, String>)> opened;

      AlertPump pump({String? relayUrl}) {
        sockets = [];
        opened = [];
        return AlertPump(
          session: MemorySessionStore()
            ..url = typed
            ..token = 'tok',
          relay: () => relayUrl,
          open: (uri, headers) {
            opened.add((uri, headers));
            final s = FakeSocket();
            sockets.add(s);
            return s;
          },
          presenter: RecordingPresenter(),
          prefs: () => const NotifyPrefs(stayConnected: true),
        );
      }

      test('with a certificate the socket opens on the relay', () {
        fakeAsync((async) {
          final p = pump(relayUrl: relay)..start();
          async.flushMicrotasks();
          final (uri, headers) = opened.single;
          expect(uri.toString(), 'wss://relay.example.net:8443/api/events');
          expect(headers['Origin'], relay);
          expect(headers['Cookie'], 'roost_session=tok');
          p.stop();
        });
      });

      test('a relay that fails to open uses the typed address for that attempt', () {
        fakeAsync((async) {
          final p = pump(relayUrl: relay)..start();
          async.flushMicrotasks();
          sockets.single.incoming.close(); // never opened
          async.flushMicrotasks();
          expect(opened, hasLength(2), reason: 'at once, with no pause');
          expect(opened.last.$1.toString(), 'wss://mac.example.ts.net/api/events');
          expect(opened.last.$2['Origin'], typed);

          // The typed address fails too: the usual pause, then the relay is first again.
          sockets.last.incoming.close();
          async.flushMicrotasks();
          expect(opened, hasLength(2));
          async.elapse(const Duration(seconds: 1));
          expect(opened, hasLength(3));
          expect(opened.last.$1.host, 'relay.example.net');
          p.stop();
        });
      });

      test('a relay socket that was live and dropped waits its pause as before', () {
        fakeAsync((async) {
          final p = pump(relayUrl: relay)..start();
          async.flushMicrotasks();
          sockets.single.incoming.add(jsonEncode({'type': 'snapshot', 'cursor': 1, 'bots': <Object>[]}));
          async.flushMicrotasks();
          sockets.single.incoming.close();
          async.flushMicrotasks();
          expect(opened, hasLength(1));
          async.elapse(const Duration(seconds: 1));
          expect(opened.last.$1.host, 'relay.example.net');
          p.stop();
        });
      });

      test('with no certificate nothing changes: the typed address', () {
        fakeAsync((async) {
          final p = pump()..start();
          async.flushMicrotasks();
          expect(opened.single.$1.toString(), 'wss://mac.example.ts.net/api/events');
          p.stop();
        });
      });
    });
  });
}
