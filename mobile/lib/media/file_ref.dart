/// One file on a chat message (owner, 2026-12-17: send a bot files): yours,
/// or one the bot made, with the size the server kept.
class FileRef {
  const FileRef({required this.id, required this.name, required this.kind, required this.size});

  factory FileRef.fromJson(Map<String, dynamic> j) => FileRef(
        id: j['id'] as String,
        name: j['name'] as String? ?? 'File',
        kind: j['kind'] as String? ?? '',
        size: (j['size'] as num?)?.toInt() ?? 0,
      );

  final String id;
  final String name;
  final String kind;
  final int size;

  /// A fetched file of a kind Roost can't read (a zip, a song): shared, never opened.
  bool get isOther => kind == 'other';

  String get path => '/api/files/${Uri.encodeComponent(id)}';
}

List<FileRef> parseFiles(Object? raw) => [
      for (final f in (raw as List? ?? const []))
        if (f is Map && f['id'] is String) FileRef.fromJson(f.cast<String, dynamic>()),
    ];

/// "500 B", "2 KB", "1.5 MB".
String fileSizeLabel(int bytes) {
  if (bytes < 1024) return '$bytes B';
  String one(double v) => v == v.roundToDouble() ? v.toStringAsFixed(0) : v.toStringAsFixed(1);
  if (bytes < 1024 * 1024) return '${one(bytes / 1024)} KB';
  return '${one(bytes / (1024 * 1024))} MB';
}
