import 'dart:ui' as ui;

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../api/providers.dart';

/// A bot's picture is decoded no larger than this (the upload is at most 256 px too).
const avatarPictureSide = 256;

final _picturePath = RegExp(r'^/api/bots/[A-Za-z0-9_-]+/picture(\?v=[A-Za-z0-9_.-]+)?$');

/// Only the gateway's own picture route is ever fetched for an avatar.
bool isAvatarPicturePath(String? path) => path != null && _picturePath.hasMatch(path);

/// A bot's picture (Avatar.picture), fetched with the app's session and decoded once.
final avatarPictureProvider = FutureProvider.family<ui.Image, String>((ref, path) async {
  if (!isAvatarPicturePath(path)) throw ArgumentError.value(path, 'path', 'not a bot picture');
  final bytes = await ref.read(apiClientProvider).getBytes(path);
  try {
    final codec = await ui.instantiateImageCodec(bytes, targetWidth: avatarPictureSide);
    final frame = await codec.getNextFrame();
    codec.dispose();
    return frame.image;
  } on Exception catch (e) {
    debugPrint('avatar picture could not be decoded: $e');
    rethrow;
  }
});
