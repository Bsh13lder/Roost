import 'dart:io' show HandshakeException, HttpException, SocketException, TlsException;
import 'dart:typed_data';

import 'package:dio/dio.dart';

import '../door/door_client.dart';
import '../door/door_identity.dart';
import '../door/roads.dart';
import 'api_error.dart';
import 'session_store.dart';

export '../door/door_client.dart' show idleSocketTimeout;

/// What the client needs to know about the current sign-in: the address you
/// typed, the relay's when this phone has its certificate, and the session
/// (the same one on every road).
class Connection {
  const Connection({required this.baseUrl, this.token, this.relayUrl});

  final String baseUrl;
  final String? token;
  final String? relayUrl;

  /// The ways to Roost, best first.
  List<String> get roads => _roadsOf(this);
}

List<String> _roadsOf(Connection c) =>
    roads(relayUrl: c.relayUrl, tailscaleUrl: c.baseUrl);

/// Shown when no answer came back at all.
const unreachableMessage =
    "Can't reach Roost. Check that it is running and the gateway address is "
    'right. On a phone plugged in by USB, run: '
    'adb reverse tcp:18800 tcp:18800';

typedef ConnectionReader = Connection Function();

/// Request extras: the road one try goes by, and whether another road is
/// still left to try after it.
const _roadKey = 'roost.road';
const _moreRoadsKey = 'roost.more_roads';

/// True when no answer came back at all: the connection was refused or timed
/// out, or the host could not be found. A slow reply (receive timeout) or any
/// status the gateway sent is not this.
bool isUnreachable(DioException e) {
  if (e.response != null) return false;
  return switch (e.type) {
    DioExceptionType.connectionError ||
    DioExceptionType.connectionTimeout => true,
    DioExceptionType.unknown => e.error is SocketException,
    _ => false,
  };
}

/// True when a try on one road may go again on the next road.
///
/// A read (GET, HEAD) moves on when nothing answered (see [isUnreachable]) or
/// when it was cut before any answer, which is how a door that no longer
/// knows this phone's certificate looks. A write (anything else) moves on
/// only when no byte of it can have gone out: the connection timed out, or
/// opening it raised a [SocketException], or its TLS handshake never finished
/// (a [HandshakeException]: a relay whose tunnel is down accepts and hangs up,
/// and no HTTP byte is written before the handshake is done). dio also reports a connection that
/// closed after the body was sent as a connection error (with an
/// [HttpException]), and a socket that broke while sending as unknown;
/// neither sends a write again, so nothing is posted, allowed or paid twice.
bool roadFailed(DioException e) {
  if (e.response != null) return false;
  final method = e.requestOptions.method.toUpperCase();
  if (method != 'GET' && method != 'HEAD') {
    return e.type == DioExceptionType.connectionTimeout ||
        e.error is HandshakeException ||
        (e.type == DioExceptionType.connectionError &&
            e.error is SocketException);
  }
  if (isUnreachable(e)) return true;
  return e.type == DioExceptionType.unknown &&
      (e.error is HttpException || e.error is TlsException);
}

/// The one HTTP client. Every request carries `Origin: <gateway URL>` (the
/// gateway refuses a mutating request without an allowed Origin) and the
/// session cookie, where the gateway URL is the road the request goes by: the
/// relay first, then the address you typed. A request whose road failed
/// before it can have arrived (see [roadFailed]) goes again on the next road,
/// and the road that answered is remembered. A 401 on a signed-in request calls [onUnauthorized].
class ApiClient {
  ApiClient({
    required ConnectionReader connection,
    required this.onUnauthorized,
    this.onSession,
    this.onUnreachable,
    this.onAnswered,
    DoorIdentityReader? identity,
    RoadPicker? picker,
    HttpClientAdapter? adapter,
  })  : _connection = connection,
        _identity = identity ?? _noIdentity,
        _picker = picker ?? RoadPicker(),
        dio = Dio(BaseOptions(
          connectTimeout: const Duration(seconds: 10),
          receiveTimeout: const Duration(seconds: 30),
        )) {
    _ownsAdapter = adapter == null;
    dio.httpClientAdapter = adapter ?? _networkAdapter();
    dio.interceptors.add(InterceptorsWrapper(
      onRequest: _addHeaders,
      onResponse: _captureSession,
      onError: _noteReach,
    ));
  }

  final Dio dio;
  final ConnectionReader _connection;
  final DoorIdentityReader _identity;
  final RoadPicker _picker;
  late final bool _ownsAdapter;
  final void Function() onUnauthorized;

  /// Called with the cookie value a response sets.
  final void Function(String token)? onSession;

  /// No answer at all came back (see [isUnreachable]) and the request is not
  /// going on by another road: none is left, or it is a write that may have
  /// been sent.
  final void Function()? onUnreachable;

  /// The gateway answered, whatever the status.
  final void Function()? onAnswered;

  void _addHeaders(RequestOptions options, RequestInterceptorHandler h) {
    final c = _connection();
    final asked = options.extra[_roadKey];
    final road = asked is String ? asked : _picker.current(c.roads);
    options.baseUrl = road;
    options.headers['Origin'] = road;
    final token = c.token;
    if (token != null) {
      options.headers['Cookie'] = '$sessionCookieName=$token';
    }
    h.next(options);
  }

  void _captureSession(Response<dynamic> r, ResponseInterceptorHandler h) {
    final cookies = r.headers['set-cookie'] ?? const <String>[];
    for (final line in cookies) {
      final match = RegExp('$sessionCookieName=([^;]*)').firstMatch(line);
      if (match != null && match.group(1)!.isNotEmpty) {
        onSession?.call(match.group(1)!);
      }
    }
    onAnswered?.call();
    h.next(r);
  }

  void _noteReach(DioException e, ErrorInterceptorHandler h) {
    if (isUnreachable(e)) {
      // The request goes on by another road: not offline yet.
      final more = e.requestOptions.extra[_moreRoadsKey] == true;
      if (more && roadFailed(e)) return h.next(e);
      _freshSockets();
      onUnreachable?.call();
    } else if (e.response != null) {
      onAnswered?.call();
    }
    h.next(e);
  }

  static DoorIdentity? _noIdentity() => null;

  HttpClientAdapter _networkAdapter() => RoadAdapter(_identity);

  /// Runs one request on the roads in turn, starting with the one that last
  /// answered: [attempt] gets the extras that name its road and is called
  /// again only when that road failed (see [roadFailed]).
  Future<T> _onRoads<T>(
      Future<T> Function(Map<String, Object?> extra) attempt) async {
    final all = _connection().roads;
    final order = _picker.order(all);
    for (var i = 0;; i++) {
      final road = order[i];
      final more = i < order.length - 1;
      try {
        final result =
            await attempt({_roadKey: road, _moreRoadsKey: more});
        _picker.answered(road, all);
        return result;
      } on DioException catch (e) {
        if (e.response != null) _picker.answered(road, all);
        if (!more || !roadFailed(e)) rethrow;
      }
    }
  }

  /// One request on the roads, for a caller that reads the raw error itself.
  /// [body] is asked again for each try (a stream can be sent only once).
  Future<Response<T>> send<T>(String path, Options options,
          [Object? Function()? body]) =>
      _onRoads((extra) => dio.request<T>(path,
          data: body?.call(), options: options.copyWith(extra: extra)));

  /// After no answer, the next request starts from new sockets: a pooled one
  /// from before the phone slept would only fail again.
  void _freshSockets() {
    if (!_ownsAdapter) return;
    final old = dio.httpClientAdapter;
    dio.httpClientAdapter = _networkAdapter();
    old.close(force: true);
  }

  Future<dynamic> get(String path) => _send('GET', path);

  /// [receiveTimeout] for a route that works a while before answering.
  Future<dynamic> post(String path, [Object? body, Duration? receiveTimeout]) =>
      _send('POST', path, body, receiveTimeout);

  Future<dynamic> put(String path, [Object? body]) => _send('PUT', path, body);

  Future<dynamic> patch(String path, [Object? body]) =>
      _send('PATCH', path, body);

  Future<dynamic> delete(String path, [Object? body]) =>
      _send('DELETE', path, body);

  Future<dynamic> _send(String method, String path,
      [Object? body, Duration? receiveTimeout]) async {
    try {
      final r = await send<dynamic>(
        path,
        Options(method: method, receiveTimeout: receiveTimeout),
        () => body,
      );
      return r.data;
    } on DioException catch (e) {
      throw _map(e, signedIn: true);
    }
  }

  /// A body of raw bytes (a picture), with its own content type.
  Future<dynamic> postBytes(
      String path, Uint8List bytes, String contentType,
      {Duration? receiveTimeout}) async {
    try {
      final r = await send<dynamic>(
        path,
        Options(
          method: 'POST',
          contentType: contentType,
          receiveTimeout: receiveTimeout,
          headers: {Headers.contentLengthHeader: bytes.length},
        ),
        () => Stream.fromIterable([bytes]),
      );
      return r.data;
    } on DioException catch (e) {
      throw _map(e, signedIn: true);
    }
  }

  /// The raw bytes of a GET (a spoken part, a voice sample), with the session
  /// cookie, so a player never needs it.
  Future<Uint8List> getBytes(String path, {Duration? receiveTimeout}) async {
    try {
      final r = await send<List<int>>(
        path,
        Options(
          method: 'GET',
          responseType: ResponseType.bytes,
          receiveTimeout: receiveTimeout,
        ),
      );
      final data = r.data ?? const <int>[];
      return data is Uint8List ? data : Uint8List.fromList(data);
    } on DioException catch (e) {
      throw _map(e, signedIn: true);
    }
  }

  /// Saves the body of a GET to [savePath] (the session cookie goes along),
  /// reporting (received, total) as it arrives; total is -1 when unknown.
  Future<void> download(String path, String savePath,
      {void Function(int received, int total)? onProgress}) async {
    try {
      await _onRoads((extra) => dio.download(path, savePath,
          onReceiveProgress: onProgress, options: Options(extra: extra)));
    } on DioException catch (e) {
      throw _map(e, signedIn: true);
    }
  }

  /// A 401 here is a wrong password, not an expired session.
  Future<dynamic> login(String username, String password) async {
    try {
      final r = await send<dynamic>(
        '/api/auth/login',
        Options(method: 'POST'),
        () => {'username': username, 'password': password},
      );
      return r.data;
    } on DioException catch (e) {
      if (e.response?.statusCode == 401) {
        throw const ApiException('Wrong username or password.', status: 401);
      }
      if (e.response?.statusCode == 429) {
        throw const ApiException(
            'Too many login attempts. Wait a few minutes and try again.',
            status: 429);
      }
      throw _map(e, signedIn: false);
    }
  }

  ApiException _map(DioException e, {required bool signedIn}) {
    final status = e.response?.statusCode;
    if (status == 401) {
      if (signedIn) onUnauthorized();
      return const ApiException('Please sign in again.', status: 401);
    }
    if (status == 403) {
      return ApiException(
          'The gateway refused this app (${_connection().baseUrl}).',
          status: 403);
    }
    if (status == 404) {
      return const ApiException("That wasn't found.", status: 404);
    }
    if (status == 429) {
      return const ApiException('Too many tries. Wait a moment.', status: 429);
    }
    if (status != null && status >= 500) {
      return ApiException('Roost had a problem. Try again.',
          status: status, body: e.response?.data);
    }
    final detail = _detail(e.response?.data);
    if (status == 409) {
      return ApiException(detail ?? 'This changed somewhere else.',
          status: 409, body: e.response?.data);
    }
    if (detail != null) return ApiException(detail, status: status);
    if (status != null) {
      return ApiException('Roost refused that (error $status).',
          status: status);
    }
    return const ApiException(unreachableMessage);
  }

  String? _detail(Object? data) {
    if (data is Map && data['detail'] is String) {
      return data['detail'] as String;
    }
    return null;
  }
}
