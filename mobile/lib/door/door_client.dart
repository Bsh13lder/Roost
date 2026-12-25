import 'dart:convert';
import 'dart:typed_data';
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:dio/io.dart';
import 'package:web_socket_channel/io.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import 'door_identity.dart';

/// Kept-alive sockets die quietly when the phone sleeps or its VPN reconnects,
/// so an idle one is let go soon.
const idleSocketTimeout = Duration(seconds: 5);

/// How long opening a connection may take: a road that does not answer is left for the next one.
const roadConnectTimeout = Duration(seconds: 10);

/// Throws when the PKCS#12 file, its password or the CA cannot be read.
SecurityContext _strictContext(DoorIdentity identity) =>
    SecurityContext(withTrustedRoots: false)
      ..setTrustedCertificatesBytes(utf8.encode(identity.caPem))
      ..useCertificateChainBytes(identity.p12, password: identity.password)
      ..usePrivateKeyBytes(identity.p12, password: identity.password);

/// Whether this phone can use [identity] at all (checked before it is kept).
bool doorUsable(DoorIdentity identity) {
  try {
    _strictContext(identity);
    return true;
  } on IOException {
    return false;
  } on ArgumentError {
    return false;
  }
}

/// What the relay road trusts and shows: only the door's own CA, never the public ones, and this phone's
/// certificate. Null with no identity (the plain client). An identity that cannot be read trusts nothing, so
/// its road fails closed.
SecurityContext? doorContext(DoorIdentity? identity) {
  if (identity == null) return null;
  try {
    return _strictContext(identity);
  } on IOException {
    return SecurityContext(withTrustedRoots: false);
  } on ArgumentError {
    return SecurityContext(withTrustedRoots: false);
  }
}

/// The HTTP client for the relay road with [identity], or today's plain client with none.
HttpClient doorHttpClient(DoorIdentity? identity) => HttpClient(context: doorContext(identity))
  ..idleTimeout = idleSocketTimeout
  ..connectionTimeout = roadConnectTimeout;

/// Whether [uri] is the relay itself: the certificate goes there and nowhere else.
bool onDoor(Uri uri, DoorIdentity? identity) {
  if (identity == null) return false;
  final relay = Uri.parse(identity.relayUrl);
  return uri.host.toLowerCase() == relay.host.toLowerCase() &&
      uri.port == relay.port &&
      (uri.scheme == 'https' || uri.scheme == 'wss');
}

typedef DoorIdentityReader = DoorIdentity? Function();

/// One adapter, two sets of sockets: a request to the relay goes out with the phone's certificate and the
/// door's CA, every other request through the plain client it always used.
class RoadAdapter implements HttpClientAdapter {
  RoadAdapter(this._identity);

  final DoorIdentityReader _identity;
  final HttpClientAdapter _plain = _adapterFor(null);
  HttpClientAdapter? _door;
  DoorIdentity? _doorOf;

  static HttpClientAdapter _adapterFor(DoorIdentity? identity) =>
      IOHttpClientAdapter(createHttpClient: () => doorHttpClient(identity));

  HttpClientAdapter _doorAdapter(DoorIdentity identity) {
    final kept = _door;
    if (kept != null && identical(_doorOf, identity)) return kept;
    kept?.close(force: true); // another certificate: the old sockets showed the old one
    _doorOf = identity;
    return _door = _adapterFor(identity);
  }

  @override
  Future<ResponseBody> fetch(RequestOptions options, Stream<Uint8List>? requestStream,
      Future<void>? cancelFuture) {
    final identity = _identity();
    final adapter =
        identity != null && onDoor(options.uri, identity) ? _doorAdapter(identity) : _plain;
    return adapter.fetch(options, requestStream, cancelFuture);
  }

  @override
  void close({bool force = false}) {
    _plain.close(force: force);
    _door?.close(force: force);
    _door = null;
    _doorOf = null;
  }
}

/// Opens a socket; one to the relay shows the phone's certificate, any other is opened as before.
WebSocketChannel openDoorSocket(Uri uri, Map<String, String> headers, DoorIdentity? identity) =>
    IOWebSocketChannel.connect(
      uri,
      headers: headers,
      customClient: onDoor(uri, identity) ? doorHttpClient(identity) : null,
    );
