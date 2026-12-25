import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

/// Opens an http(s) link as a browser tab over Roost (Custom Tabs). The Android side is a small
/// method channel in `MainActivity.kt` (no plugin): `open` with `url`, an
/// http(s) address only, as Android's own view intent.
abstract class LinkOpener {
  /// Whether a browser took the link.
  Future<bool> open(String url);
}

const linksChannelName = 'roost/links';

class ChannelLinkOpener implements LinkOpener {
  const ChannelLinkOpener([this._channel = const MethodChannel(linksChannelName)]);

  final MethodChannel _channel;

  @override
  Future<bool> open(String url) async {
    try {
      return await _channel.invokeMethod<bool>('open', {'url': url}) ?? false;
    } on PlatformException {
      return false;
    }
  }
}

/// Overridden in tests with a fake.
final linkOpenerProvider =
    Provider<LinkOpener>((ref) => const ChannelLinkOpener());
