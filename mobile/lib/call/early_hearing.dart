import 'dart:async';
import 'dart:typed_data';

import 'endpointer.dart';

/// Hears your turn during your pause, before the turn is over (faster calls
/// F2): when the pause was the end, its words are ready; when you talked on,
/// they are thrown away. A failure is null, and the turn is heard again.
class EarlyHearing {
  EarlyHearing(this._transcribe);

  final Future<String> Function(Uint8List pcm) _transcribe;
  ({int pause, Future<String?> words})? _heard;

  void hear(EarlyTurn turn) => _heard = (pause: turn.id, words: _quietly(turn.pcm));

  /// The words of the turn that just ended, when nothing was said since the
  /// pause they were heard in.
  Future<String?>? take(Endpointer ears) {
    final heard = _heard;
    _heard = null;
    return heard != null && ears.holds(heard.pause) ? heard.words : null;
  }

  Future<String?> _quietly(Uint8List pcm) async {
    try {
      return await _transcribe(pcm);
    } catch (_) {
      return null; // heard again once the turn is over
    }
  }
}
