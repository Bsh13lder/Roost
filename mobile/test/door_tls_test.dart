import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/api_client.dart';
import 'package:roost_mobile/door/door_client.dart';
import 'package:roost_mobile/door/door_identity.dart';

// Real TLS on 127.0.0.1 only, and no widget test in this file: the widget binding swaps HttpClient for a fake.
// The fixture is what the gateway hands a phone (roost.door.certs.issue_device_cert: PKCS#12, PBES2 with
// AES-256), made from a temp dir with a door certificate for 127.0.0.1. It is nobody's real certificate.

const fixtures = 'test/fixtures/door';

DoorIdentity identityFor(int port) => DoorIdentity(
      id: 'dev1',
      label: 'Phone · 11 Dec',
      p12: File('$fixtures/device.p12').readAsBytesSync(),
      password: File('$fixtures/password.txt').readAsStringSync(),
      caPem: File('$fixtures/ca.pem').readAsStringSync(),
      relayUrl: 'https://127.0.0.1:$port',
    );

/// A door of sorts: TLS with the fixture's server certificate that asks for a client certificate and says
/// whose it got (403 with none).
Future<HttpServer> startDoor() async {
  final context = SecurityContext(withTrustedRoots: false)
    ..useCertificateChain('$fixtures/server.pem')
    ..usePrivateKey('$fixtures/server.key')
    ..setTrustedCertificates('$fixtures/ca.pem')
    ..setClientAuthorities('$fixtures/ca.pem');
  final server = await HttpServer.bindSecure(InternetAddress.loopbackIPv4, 0, context,
      requestClientCertificate: true);
  server.listen((request) {
    final subject = request.certificate?.subject;
    request.response
      ..statusCode = subject == null ? 403 : 200
      ..headers.contentType = ContentType.json
      ..write(jsonEncode({
        'subject': subject,
        'origin': request.headers.value('origin'),
        'cookie': request.headers.value('cookie'),
      }))
      ..close();
  });
  return server;
}

/// The typed address: plain HTTP on this machine.
Future<HttpServer> startPlain() async {
  final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
  server.listen((request) => request.response
    ..headers.contentType = ContentType.json
    ..write(jsonEncode({'plain': true, 'origin': request.headers.value('origin')}))
    ..close());
  return server;
}

/// A port on this machine where nothing listens.
Future<int> deadPort() async {
  final socket = await ServerSocket.bind(InternetAddress.loopbackIPv4, 0);
  final port = socket.port;
  await socket.close();
  return port;
}

void main() {
  test("the phone's PKCS#12 loads and the door sees its certificate", () async {
    final door = await startDoor();
    addTearDown(() => door.close(force: true));
    final client = doorHttpClient(identityFor(door.port));
    addTearDown(() => client.close(force: true));
    final response =
        await (await client.getUrl(Uri.parse('https://127.0.0.1:${door.port}/'))).close();
    expect(response.statusCode, 200);
    final body = jsonDecode(await utf8.decodeStream(response)) as Map;
    expect(body['subject'], '/CN=d-fixtured');
  });

  test('the client gives a connection ten seconds to open, with or without a certificate', () {
    for (final client in [doorHttpClient(null), doorHttpClient(identityFor(1))]) {
      addTearDown(() => client.close(force: true));
      expect(client.connectionTimeout, const Duration(seconds: 10));
      expect(client.idleTimeout, idleSocketTimeout);
    }
  });

  test("a client without the CA refuses the door's certificate", () async {
    final door = await startDoor();
    addTearDown(() => door.close(force: true));
    final client = doorHttpClient(null); // the public roots only
    addTearDown(() => client.close(force: true));
    await expectLater(client.getUrl(Uri.parse('https://127.0.0.1:${door.port}/')),
        throwsA(isA<HandshakeException>()));
  });

  test('the one client shows the certificate on the relay road and not on the typed one', () async {
    final door = await startDoor();
    final plain = await startPlain();
    addTearDown(() => door.close(force: true));
    addTearDown(() => plain.close(force: true));
    final identity = identityFor(door.port);
    final typed = 'http://127.0.0.1:${plain.port}';
    final api = ApiClient(
      connection: () => Connection(baseUrl: typed, token: 'tok', relayUrl: identity.relayUrl),
      onUnauthorized: () {},
      identity: () => identity,
    );
    addTearDown(() => api.dio.close(force: true));
    final answer = await api.get('/api/auth/me') as Map;
    expect(answer['subject'], '/CN=d-fixtured');
    expect(answer['origin'], identity.relayUrl);
    expect(answer['cookie'], 'roost_session=tok');
  });

  test('a relay that is down falls back to the typed address in the same request', () async {
    final plain = await startPlain();
    addTearDown(() => plain.close(force: true));
    final identity = identityFor(await deadPort());
    final typed = 'http://127.0.0.1:${plain.port}';
    var unreachable = 0;
    final api = ApiClient(
      connection: () => Connection(baseUrl: typed, token: 'tok', relayUrl: identity.relayUrl),
      onUnauthorized: () {},
      onUnreachable: () => unreachable++,
      identity: () => identity,
    );
    addTearDown(() => api.dio.close(force: true));
    final answer = await api.get('/api/auth/me') as Map;
    expect(answer, {'plain': true, 'origin': typed});
    expect(unreachable, 0);
  });

  test("a relay whose certificate this phone can't check: a read moves on, and the road is remembered", () async {
    final door = await startDoor();
    final plain = await startPlain();
    addTearDown(() => door.close(force: true));
    addTearDown(() => plain.close(force: true));
    final typed = 'http://127.0.0.1:${plain.port}';
    // No identity, so nothing vouches for the door's certificate: the handshake fails before any answer.
    final api = ApiClient(
      connection: () =>
          Connection(baseUrl: typed, token: 'tok', relayUrl: 'https://127.0.0.1:${door.port}'),
      onUnauthorized: () {},
      identity: () => null,
    );
    addTearDown(() => api.dio.close(force: true));
    expect(await api.get('/api/auth/me'), {'plain': true, 'origin': typed});
    expect(await api.post('/api/x'), {'plain': true, 'origin': typed});
  });

  test('a relay that accepts and hangs up (its tunnel is down): a write goes on to the typed road, once', () async {
    // What the relay does with no tunnel behind it: the TCP connection opens and is closed at once.
    final relay = await ServerSocket.bind(InternetAddress.loopbackIPv4, 0);
    var relayConnections = 0;
    relay.listen((socket) {
      relayConnections++;
      socket.destroy();
    });
    final posts = <String>[];
    final plain = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    plain.listen((request) async {
      posts.add('${request.method} ${request.uri.path} ${await utf8.decodeStream(request)}');
      request.response
        ..headers.contentType = ContentType.json
        ..write(jsonEncode({'plain': true}));
      await request.response.close();
    });
    addTearDown(relay.close);
    addTearDown(() => plain.close(force: true));
    final identity = identityFor(relay.port);
    var unreachable = 0;
    final api = ApiClient(
      connection: () => Connection(
          baseUrl: 'http://127.0.0.1:${plain.port}', token: 'tok', relayUrl: identity.relayUrl),
      onUnauthorized: () {},
      onUnreachable: () => unreachable++,
      identity: () => identity,
    );
    addTearDown(() => api.dio.close(force: true));

    expect(await api.post('/api/x', {'n': 1}), {'plain': true});
    expect(relayConnections, 1);
    expect(posts, ['POST /api/x {"n":1}']);
    expect(unreachable, 0);
  });

  test('the two roads have their own sockets: a bad identity never weakens the typed road', () async {
    final plain = await startPlain();
    addTearDown(() => plain.close(force: true));
    final broken = DoorIdentity(
        id: 'x',
        label: 'x',
        p12: utf8.encode('nope'),
        password: 'pw',
        caPem: 'nope',
        relayUrl: 'https://127.0.0.1:${await deadPort()}');
    final typed = 'http://127.0.0.1:${plain.port}';
    final api = ApiClient(
      connection: () => Connection(baseUrl: typed, relayUrl: broken.relayUrl),
      onUnauthorized: () {},
      identity: () => broken,
    );
    addTearDown(() => api.dio.close(force: true));
    expect(await api.get('/x'), {'plain': true, 'origin': typed});
  });
}
