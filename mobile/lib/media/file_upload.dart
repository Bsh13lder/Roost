import 'dart:typed_data';

import 'package:dio/dio.dart';

import '../api/api_client.dart';
import 'file_ref.dart';

/// Uploads one file to a chat's thread; throws [ApiException] with the
/// server's plain sentence (too big, can't read this kind of file).
/// Share → Roost reuses this.
Future<FileRef> uploadFile(ApiClient api, String threadId, String name, Uint8List bytes) async {
  final form = FormData.fromMap({'file': MultipartFile.fromBytes(bytes, filename: name)});
  final r = await api.post('/api/threads/${Uri.encodeComponent(threadId)}/files', form,
      const Duration(seconds: 120));
  return FileRef.fromJson((r as Map).cast<String, dynamic>());
}
