import 'dart:async';
import 'dart:convert';

import 'package:web_socket_channel/web_socket_channel.dart';

import '../api/session_store.dart';
import '../live/live_connection.dart' show SocketOpener, reconnectDelay;
import 'alert_digest.dart';
import 'alert_rules.dart';
import 'notify_prefs.dart';

/// The Stay connected notification's line.
const connectedLine = 'Connected to your Mac';
const reconnectingLine = 'Reconnecting to your Mac…';
const signedOutLine = 'Sign in to Roost to get alerts';

/// How long a signed-out service waits before reading the session again.
const signedOutRetry = Duration(minutes: 1);

/// Shows alerts and the service's own status line.
abstract interface class AlertPresenter {
  Future<void> show(AlertCard card);
  Future<void> status(String line);

  /// Takes the bot's notifications off the phone (you are reading its chat).
  Future<void> clearBot(String botId);
}

/// The Stay connected service's work: one `/api/events` socket to the Mac,
/// kept open with a growing pause between tries and resumed from the last
/// cursor, each frame read by an [AlertBook] and folded per bot by
/// [AlertDigests]. It never reads a chat over HTTP.
class AlertPump {
  AlertPump({
    required SessionStore session,
    required SocketOpener open,
    required AlertPresenter presenter,
    required NotifyPrefs Function() prefs,
    String? Function()? relay,
    DateTime Function()? now,
  })  : _session = session,
        _relay = relay ?? _noRelay,
        _open = open,
        _presenter = presenter,
        _prefs = prefs,
        _now = now ?? DateTime.now;

  final SessionStore _session;
  final SocketOpener _open;

  /// The relay's address when this phone keeps its certificate, else null.
  final String? Function() _relay;
  static String? _noRelay() => null;
  final AlertPresenter _presenter;
  final NotifyPrefs Function() _prefs;
  final DateTime Function() _now;
  final AlertBook _book = AlertBook();
  AlertDigests _digests = const AlertDigests();
  AppFocus _focus = AppFocus.away;

  /// What the app shows now (sent by the app; away when it is closed). Opening
  /// a bot's chat ends its digest, so its next alert is loud again, and takes
  /// that bot's notifications off the phone: you have seen them (owner,
  /// 2026-12-06: old notifications stayed after reading them in the app).
  AppFocus get focus => _focus;
  set focus(AppFocus next) {
    final before = _focus.visible ? _focus.openChatBotId : null;
    _focus = next;
    final open = next.visible ? next.openChatBotId : null;
    if (open == null) return;
    _digests = _digests.forget(open);
    if (open != before) unawaited(_presenter.clearBot(open));
  }

  WebSocketChannel? _channel;
  StreamSubscription<dynamic>? _sub;
  Timer? _retry;
  int _cursor = 0;
  int _failures = 0;
  bool _stopped = false;
  bool _live = false;

  /// The open socket went to the relay (and not to the typed address).
  bool _onRelay = false;

  void start() {
    _stopped = false;
    unawaited(_connect());
  }

  void stop() {
    _stopped = true;
    _retry?.cancel();
    _sub?.cancel();
    _channel?.sink.close();
    _channel = null;
  }

  /// One attempt starts on the relay when there is one; [typedOnly] is the
  /// same attempt going on by the address you typed after the relay failed.
  Future<void> _connect({bool typedOnly = false}) async {
    if (_stopped) return;
    final base = await _session.readBaseUrl();
    final token = await _session.readToken();
    if (_stopped) return;
    if (base == null || token == null) {
      await _presenter.status(signedOutLine);
      _retry = Timer(signedOutRetry, () => unawaited(_connect()));
      return;
    }
    final relay = typedOnly ? null : _relay();
    _onRelay = relay != null && relay != base;
    final road = _onRelay ? relay! : base;
    final url = Uri.parse(road);
    final uri = url.replace(scheme: url.scheme == 'https' ? 'wss' : 'ws', path: '/api/events');
    try {
      _channel = _open(uri, {'Origin': road, 'Cookie': 'roost_session=$token'});
    } catch (_) {
      _again();
      return;
    }
    _live = false;
    _sub = _channel!.stream.listen(_onData, onDone: _again, onError: (_) => _again(), cancelOnError: true);
    if (_cursor > 0) _channel!.sink.add(jsonEncode({'type': 'resume', 'cursor': _cursor}));
  }

  void _onData(dynamic data) {
    if (data is! String) return;
    final Object? decoded;
    try {
      decoded = jsonDecode(data);
    } on FormatException {
      return;
    }
    if (decoded is! Map) return;
    final frame = decoded.cast<String, dynamic>();
    final seq = frame['cursor'] ?? frame['seq'];
    if (seq is int && seq > _cursor && frame['type'] != 'text_delta') _cursor = seq;
    _failures = 0;
    if (!_live) {
      _live = true;
      unawaited(_presenter.status(connectedLine));
    }
    final prefs = _prefs();
    final now = _now();
    final alert = _book.take(frame, prefs: prefs, focus: _focus, now: now);
    if (alert == null) return;
    final folded = _digests.fold(alert, now, combine: prefs.combine);
    _digests = folded.digests;
    unawaited(_presenter.show(folded.card));
  }

  void _again() {
    if (_stopped) return;
    _sub?.cancel();
    _channel = null;
    if (_onRelay && !_live) {
      // The relay never opened: the typed address, now, for this attempt.
      _onRelay = false;
      unawaited(_connect(typedOnly: true));
      return;
    }
    unawaited(_presenter.status(reconnectingLine));
    _retry?.cancel();
    _retry = Timer(reconnectDelay(_failures++), () => unawaited(_connect()));
  }
}
