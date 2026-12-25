import 'dart:convert';
import 'dart:typed_data';

import '../api/gateway_url.dart';
import '../api/session_store.dart';

export '../api/session_store.dart' show doorIdentityKey;

/// This phone's certificate for the private road, as the gateway handed it over once (`POST /api/door/devices`):
/// the PKCS#12 file with the phone's own key, its password, the one CA to trust and the relay's address. It is
/// kept only in the phone's secure storage, under one key, and is shown to nothing but the relay.
class DoorIdentity {
  const DoorIdentity({
    required this.id,
    required this.label,
    required this.p12,
    required this.password,
    required this.caPem,
    required this.relayUrl,
  });

  /// The gateway's id for this phone (what Remove names) and its fixed label ("Phone · 11 Dec").
  final String id;
  final String label;
  final Uint8List p12;
  final String password;
  final String caPem;

  /// `https://<host>:<port>`, with no path.
  final String relayUrl;

  /// The same names as the gateway's answer, so one reader serves both.
  Map<String, Object?> toJson() => {
        'id': id,
        'label': label,
        'p12': base64Encode(p12),
        'password': password,
        'ca_pem': caPem,
        'relay_url': relayUrl,
      };

  /// Null for anything that is not a whole identity: neither the wire nor the kept copy is trusted.
  static DoorIdentity? fromJson(Object? data) {
    if (data is! Map) return null;
    final id = _words(data['id']);
    final label = _words(data['label']);
    final password = _words(data['password']);
    final caPem = _words(data['ca_pem']);
    final relayUrl = relayOrigin(data['relay_url']);
    final p12 = _bytes(data['p12']);
    if (id == null ||
        label == null ||
        password == null ||
        caPem == null ||
        relayUrl == null ||
        p12 == null) {
      return null;
    }
    return DoorIdentity(
        id: id, label: label, p12: p12, password: password, caPem: caPem, relayUrl: relayUrl);
  }
}

String? _words(Object? value) => value is String && value.isNotEmpty ? value : null;

Uint8List? _bytes(Object? value) {
  if (value is! String || value.isEmpty) return null;
  try {
    return base64Decode(value);
  } on FormatException {
    return null;
  }
}

/// A relay address as it is used: an https origin with no path, or null for anything else.
String? relayOrigin(Object? raw) {
  if (raw is! String) return null;
  final url = checkGatewayUrl(raw).url;
  return url != null && url.startsWith('https://') ? url : null;
}

/// The kept identity, or null when there is none or it cannot be read.
Future<DoorIdentity?> readDoorIdentity(SessionStore store) async {
  final text = await store.readDoor();
  if (text == null) return null;
  try {
    return DoorIdentity.fromJson(jsonDecode(text));
  } on FormatException {
    return null;
  }
}

/// Keeps [identity]; null deletes it.
Future<void> writeDoorIdentity(SessionStore store, DoorIdentity? identity) =>
    store.writeDoor(identity == null ? null : jsonEncode(identity.toJson()));
