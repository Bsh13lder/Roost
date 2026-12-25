import '../api/gateway_url.dart';

/// After falling back from the relay, how long until a request tries it again.
const doorRetryAfter = Duration(minutes: 2);

const privateRoadName = 'Private road';
const tailscaleRoadName = 'Tailscale';
const usbRoadName = 'This phone by USB';

/// The ways to Roost, best first: the relay when this phone has its certificate, then the address you typed
/// (your Tailscale address, or 127.0.0.1 over USB).
List<String> roads({required String? relayUrl, required String tailscaleUrl}) => [
      if (relayUrl != null && relayUrl != tailscaleUrl) relayUrl,
      tailscaleUrl,
    ];

/// A road in plain words.
String roadName(String road, {required String? relayUrl}) {
  if (road == relayUrl) return privateRoadName;
  final host = Uri.tryParse(road)?.host.toLowerCase();
  return localGatewayHosts.contains(host) ? usbRoadName : tailscaleRoadName;
}

/// Remembers the road that last answered, so a relay that is down costs one wait and not one per request.
/// The first road gets another try [doorRetryAfter] after the fallback.
class RoadPicker {
  RoadPicker({DateTime Function()? now, this.onChanged}) : _now = now ?? DateTime.now;

  final DateTime Function() _now;

  /// Called when another road becomes the one that answers.
  final void Function(String road)? onChanged;

  String? _road;
  DateTime? _fellBackAt;

  /// The road that last answered, if any did.
  String? get inUse => _road;

  /// The road the next request starts on.
  String current(List<String> all) {
    final road = _road;
    if (road == null || !all.contains(road) || road == all.first) return all.first;
    final since = _fellBackAt;
    final wait = since == null ? null : _now().difference(since);
    return wait == null || wait >= doorRetryAfter ? all.first : road;
  }

  /// Every road once, starting with [current].
  List<String> order(List<String> all) {
    final first = current(all);
    return [first, for (final road in all) if (road != first) road];
  }

  /// [road] answered (any status counts).
  void answered(String road, List<String> all) {
    final was = _road;
    if (road == all.first) {
      _fellBackAt = null;
    } else if (current(all) != road) {
      // A fresh fallback, or the relay's new try just failed: the wait starts now.
      _fellBackAt = _now();
    }
    _road = road;
    if (was != road) onChanged?.call(road);
  }
}
