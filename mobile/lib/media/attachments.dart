import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../api/api_client.dart';
import '../api/api_error.dart';
import '../api/providers.dart';
import 'file_ref.dart';
import 'file_source.dart';
import 'file_upload.dart';
import 'media_ref.dart';

/// The server's cap on pictures per message, and the phone's on photos.
const mediaMax = 8;
const photosMax = 4;
const videoTooBig = 'A video takes all 8 picture places. Remove the photos first.';
const tooManyPhotos = 'Up to 4 photos at a time.';

/// One picture waiting above the composer: a photo, or a frame of a video.
/// [uploaded] is set once the server took it, so a retry skips it.
class Attachment {
  const Attachment(this.key, this.bytes, {this.video = false, this.uploaded});

  final int key;
  final Uint8List bytes;
  final bool video;
  final MediaRef? uploaded;

  Attachment taken(MediaRef ref) => Attachment(key, bytes, video: video, uploaded: ref);
}

/// One file waiting above the composer; [uploaded] is set once the server took it.
class TrayFile {
  const TrayFile(this.key, this.name, this.bytes, {this.uploaded});

  final int key;
  final String name;
  final Uint8List bytes;
  final FileRef? uploaded;

  TrayFile taken(FileRef ref) => TrayFile(key, name, bytes, uploaded: ref);
}

/// The server's cap on files per message.
const filesMax = 10;

class TrayState {
  const TrayState(this.items, {this.files = const [], this.busy = false, this.done = 0, this.error, this.nextKey = 0});

  factory TrayState.empty() => const TrayState([]);

  final List<Attachment> items;
  final List<TrayFile> files;
  final bool busy;

  /// Pictures uploaded so far in this Send.
  final int done;
  final String? error;
  final int nextKey;

  bool get isEmpty => items.isEmpty && files.isEmpty;
  bool get hasVideo => items.any((a) => a.video);
  int get room => mediaMax - items.length;

  TrayState copy({List<Attachment>? items, List<TrayFile>? files, bool? busy, int? done, String? Function()? error, int? nextKey}) =>
      TrayState(items ?? this.items,
          files: files ?? this.files,
          busy: busy ?? this.busy,
          done: done ?? this.done,
          error: error != null ? error() : this.error,
          nextKey: nextKey ?? this.nextKey);

  TrayState _added(List<Uint8List> pictures, {required bool video}) => copy(
        items: [
          ...items,
          for (var i = 0; i < pictures.length; i++) Attachment(nextKey + i, pictures[i], video: video),
        ],
        nextKey: nextKey + pictures.length,
        error: () => null,
      );

  TrayState withPhotos(List<Uint8List> photos) {
    final photoCount = items.where((a) => !a.video).length;
    if (hasVideo || photoCount + photos.length > photosMax) return copy(error: () => hasVideo ? videoTooBig : tooManyPhotos);
    return _added(photos, video: false);
  }

  /// What the File picker gave: a picture joins the photos (the bot sees it),
  /// any other file the files; one too big or unreadable is skipped and named.
  TrayState withFiles(List<PickedFile> picked) {
    final usable = [for (final f in picked) if (!f.tooBig && !f.failed) f];
    final pictures = [for (final f in usable) if (isPictureName(f.name)) f.bytes];
    final ok = [for (final f in usable) if (!isPictureName(f.name)) f];
    if (files.length + ok.length > filesMax) return copy(error: () => 'Up to $filesMax files at a time.');
    final withPictures = pictures.isEmpty ? this : withPhotos(pictures);
    if (withPictures.error != null && pictures.isNotEmpty) return withPictures;
    final skipped = [
      ?bigLine([for (final f in picked) if (f.tooBig && !f.failed) f.name]),
      ?failedLine([for (final f in picked) if (f.failed) f.name]),
    ];
    final next = withPictures.nextKey;
    return withPictures.copy(
      files: [
        ...files,
        for (var i = 0; i < ok.length; i++) TrayFile(next + i, ok[i].name, ok[i].bytes),
      ],
      nextKey: next + ok.length,
      error: () => skipped.isEmpty ? null : skipped.join(' '),
    );
  }

  TrayState withVideo(List<Uint8List> frames) {
    if (items.isNotEmpty || frames.length > mediaMax) return copy(error: () => videoTooBig);
    return _added(frames, video: true);
  }

  /// A photo goes alone; a video's frames all go together.
  TrayState withoutFile(int key) => copy(files: [for (final f in files) if (f.key != key) f], error: () => null);

  TrayState without(int key) {
    final gone = items.firstWhere((a) => a.key == key, orElse: () => items.first);
    return copy(items: [for (final a in items) if (a.key != key && !(gone.video && a.video)) a], error: () => null);
  }
}

/// The pictures waiting in one bot's composer.
class TrayController extends FamilyNotifier<TrayState, String> {
  @override
  TrayState build(String arg) => TrayState.empty();

  void addPhotos(List<Uint8List> photos) {
    if (photos.isNotEmpty) state = state.withPhotos(photos);
  }

  void addVideo(List<Uint8List> frames) {
    if (frames.isNotEmpty) state = state.withVideo(frames);
  }

  void addFiles(List<PickedFile> files) {
    if (files.isNotEmpty) state = state.withFiles(files);
  }

  void remove(int key) => state = state.without(key);

  void removeFile(int key) => state = state.withoutFile(key);

  void clear() => state = TrayState.empty();

  void fail(String message) => state = state.copy(error: () => message);

  /// Uploads every picture not yet taken, in order, and returns them all;
  /// null (with the reason in [TrayState.error]) when one fails.
  Future<List<MediaRef>?> upload(String threadId) async {
    final api = ref.read(apiClientProvider);
    state = state.copy(busy: true, done: 0, error: () => null);
    final taken = <MediaRef>[];
    for (final a in state.items) {
      final media = a.uploaded ?? await _one(api, threadId, a);
      if (media == null) return null;
      taken.add(media);
      state = state.copy(
          items: [for (final b in state.items) b.key == a.key ? b.taken(media) : b], done: taken.length);
    }
    state = state.copy(busy: false);
    return taken;
  }

  /// Uploads every file not yet taken, in order, and returns them all; null
  /// (with the reason in [TrayState.error]) when one fails.
  Future<List<FileRef>?> uploadFiles(String threadId) async {
    final api = ref.read(apiClientProvider);
    state = state.copy(busy: true, error: () => null);
    final taken = <FileRef>[];
    for (final f in state.files) {
      FileRef? file = f.uploaded;
      if (file == null) {
        try {
          file = await uploadFile(api, threadId, f.name, f.bytes);
        } on ApiException catch (e) {
          state = state.copy(busy: false, error: () => e.message);
          return null;
        }
      }
      taken.add(file);
      state = state.copy(files: [for (final g in state.files) g.key == f.key ? g.taken(file) : g]);
    }
    state = state.copy(busy: false);
    return taken;
  }

  Future<MediaRef?> _one(ApiClient api, String threadId, Attachment a) async {
    try {
      return await uploadPicture(api, threadId, a.bytes, video: a.video);
    } on ApiException catch (e) {
      state = state.copy(busy: false, error: () => e.message);
      return null;
    }
  }
}

/// Uploads one picture (or a video's frame) to a chat's thread as media;
/// throws [ApiException] with the server's plain sentence. Share → Roost
/// reuses this.
Future<MediaRef> uploadPicture(ApiClient api, String threadId, Uint8List bytes, {bool video = false}) async {
  final ext = _extension(bytes);
  final form = FormData.fromMap({
    'file': MultipartFile.fromBytes(bytes,
        filename: 'picture.$ext', contentType: DioMediaType('image', ext == 'jpg' ? 'jpeg' : ext)),
    if (video) 'video': '1',
  });
  final r = await api.post('/api/threads/${Uri.encodeComponent(threadId)}/media', form, const Duration(seconds: 60));
  final j = (r as Map).cast<String, dynamic>();
  return MediaRef(
      id: j['id'] as String,
      width: (j['width'] as num?)?.toInt() ?? 0,
      height: (j['height'] as num?)?.toInt() ?? 0,
      fromBot: false,
      video: video);
}

String _extension(Uint8List b) {
  if (b.length > 3 && b[0] == 0x89 && b[1] == 0x50) return 'png';
  if (b.length > 11 && b[8] == 0x57 && b[9] == 0x45 && b[10] == 0x42 && b[11] == 0x50) return 'webp';
  return 'jpg';
}

final trayProvider = NotifierProvider.family<TrayController, TrayState, String>(TrayController.new);
