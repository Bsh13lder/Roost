import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

const filesChannelName = 'roost/files';

/// The server's cap on one file, in the owner's words.
const fileTooBig = 'That file is bigger than 25 MB.';

/// The line for files left out for their size, or null with none.
String? bigLine(List<String> names) => names.isEmpty ? null : 'Skipped: ${names.join(', ')} (bigger than 25 MB).';

/// The line for files the phone could not read, or null with none.
String? failedLine(List<String> names) => names.isEmpty ? null : "Couldn't read ${names.join(', ')}.";

/// A picture, by its name's ending: it goes the picture way (`/media`), where
/// the bot sees it, never as a file.
const pictureExtensions = {'jpg', 'jpeg', 'png', 'webp'};

String extensionOf(String name) {
  final dot = name.lastIndexOf('.');
  return dot < 0 ? '' : name.substring(dot + 1).toLowerCase();
}

bool isPictureName(String name) => pictureExtensions.contains(extensionOf(name));

/// One file the owner picked; [tooBig] when the phone left its bytes unread.
class PickedFile {
  PickedFile(this.name, this.bytes, {this.tooBig = false, this.failed = false});

  final String name;
  final Uint8List bytes;
  final bool tooBig;

  /// The phone could not read it.
  final bool failed;
}

/// What another app shared to Roost: its files, and the words of a text-only
/// share (a link).
class SharedIn {
  const SharedIn(this.files, {this.text = ''});

  static const empty = SharedIn([]);

  final List<PickedFile> files;
  final String text;

  bool get isEmpty => files.isEmpty && text.trim().isEmpty;
}

/// Where files come from and go to on the phone (fake in tests).
abstract class FileSource {
  /// Opens the phone's file picker (several files); empty when cancelled.
  Future<List<PickedFile>> pick();

  /// What another app shared since the last ask (Share → Roost); the phone
  /// hands each share over once.
  Future<SharedIn> shared();

  /// Called when a share arrives while Roost is already in front.
  set onSharedArrived(VoidCallback? callback);

  /// Saves [bytes] under [name] in the app's own folder and opens it with the
  /// phone's viewer.
  Future<void> open(String name, Uint8List bytes);

  /// Saves [bytes] under [name] and offers the phone's share sheet (save it,
  /// send it on): for a file of a kind the phone may have no viewer for.
  Future<void> share(String name, Uint8List bytes);
}

/// The app's own Android channel (`FilesChannel.kt`; no extra package).
class PhoneFileSource implements FileSource {
  PhoneFileSource({MethodChannel? channel}) : _channel = channel ?? const MethodChannel(filesChannelName);

  final MethodChannel _channel;

  @override
  Future<List<PickedFile>> pick() async {
    try {
      final raw = await _channel.invokeListMethod<Map<Object?, Object?>>('pick') ?? const [];
      return [
        for (final f in raw)
          PickedFile(f['name'] as String? ?? 'File', (f['bytes'] as Uint8List?) ?? Uint8List(0),
              tooBig: f['tooBig'] == true, failed: f['failed'] == true),
      ];
    } on PlatformException catch (e) {
      throw FileProblem(e.message ?? "Couldn't open your files.");
    }
  }

  @override
  set onSharedArrived(VoidCallback? callback) {
    _channel.setMethodCallHandler(callback == null
        ? null
        : (call) async {
            if (call.method == 'sharedArrived') callback();
          });
  }

  @override
  Future<SharedIn> shared() async {
    try {
      final raw = await _channel.invokeMapMethod<String, Object?>('shared');
      if (raw == null) return SharedIn.empty;
      final files = (raw['files'] as List?) ?? const [];
      return SharedIn([
        for (final f in files.cast<Map<Object?, Object?>>())
          PickedFile(f['name'] as String? ?? 'File', (f['bytes'] as Uint8List?) ?? Uint8List(0),
              tooBig: f['tooBig'] == true, failed: f['failed'] == true),
      ], text: raw['text'] as String? ?? '');
    } on PlatformException {
      return SharedIn.empty;
    }
  }

  @override
  Future<void> open(String name, Uint8List bytes) => _send('open', name, bytes);

  @override
  Future<void> share(String name, Uint8List bytes) => _send('share', name, bytes);

  Future<void> _send(String method, String name, Uint8List bytes) async {
    try {
      await _channel.invokeMethod<void>(method, {'name': name, 'bytes': bytes});
    } on PlatformException catch (e) {
      throw FileProblem(e.message ?? "Couldn't open that file.");
    }
  }
}

/// Says why a file could not be picked or opened, in the owner's words.
class FileProblem implements Exception {
  const FileProblem(this.message);
  final String message;
  @override
  String toString() => message;
}

final fileSourceProvider = Provider<FileSource>((ref) => PhoneFileSource());
