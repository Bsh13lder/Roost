import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../api/api_error.dart';
import '../api/providers.dart';
import '../theme/tokens.dart';
import 'file_ref.dart';
import 'file_source.dart';

/// A file waiting above the composer: its name, ×.
class TrayFileChip extends StatelessWidget {
  const TrayFileChip({super.key, required this.name, required this.onRemove});

  final String name;
  final VoidCallback? onRemove;

  @override
  Widget build(BuildContext context) => Container(
        key: const Key('tray-file'),
        constraints: const BoxConstraints(maxWidth: 200),
        padding: const EdgeInsets.symmetric(horizontal: Tokens.space2, vertical: Tokens.space1),
        decoration: BoxDecoration(
          color: Tokens.raised,
          borderRadius: BorderRadius.circular(Tokens.radiusSm),
          border: Border.all(color: Tokens.border),
        ),
        child: Row(mainAxisSize: MainAxisSize.min, children: [
          const Icon(Icons.description_outlined, size: 16, color: Tokens.textSecondary),
          const SizedBox(width: Tokens.space1),
          Flexible(child: Text(name, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: Tokens.fsLabel))),
          if (onRemove != null)
            GestureDetector(
              key: const Key('tray-file-remove'),
              onTap: onRemove,
              child: const Padding(
                padding: EdgeInsets.only(left: Tokens.space1),
                child: Icon(Icons.close, size: 16, color: Tokens.text),
              ),
            ),
        ]),
      );
}

/// A message's files: name and size; a tap downloads one and opens it with
/// the phone's viewer.
class MessageFiles extends ConsumerWidget {
  const MessageFiles({super.key, required this.files});

  final List<FileRef> files;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    if (files.isEmpty) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(bottom: Tokens.space1),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        for (final f in files)
          Padding(
            padding: const EdgeInsets.only(bottom: Tokens.space1),
            child: InkWell(
              key: Key('file-${f.id}'),
              borderRadius: BorderRadius.circular(Tokens.radiusSm),
              onTap: () => _open(context, ref, f),
              child: Container(
                padding: const EdgeInsets.all(Tokens.space2),
                decoration: BoxDecoration(
                  border: Border.all(color: Tokens.border),
                  borderRadius: BorderRadius.circular(Tokens.radiusSm),
                ),
                child: Row(mainAxisSize: MainAxisSize.min, children: [
                  const Icon(Icons.description_outlined, size: 20, color: Tokens.textSecondary),
                  const SizedBox(width: Tokens.space2),
                  Flexible(
                    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      Text(f.name, overflow: TextOverflow.ellipsis),
                      Text(fileSizeLabel(f.size),
                          style: const TextStyle(color: Tokens.textSecondary, fontSize: Tokens.fsLabel)),
                    ]),
                  ),
                ]),
              ),
            ),
          ),
      ]),
    );
  }
}

Future<void> _open(BuildContext context, WidgetRef ref, FileRef f) async {
  final messenger = ScaffoldMessenger.maybeOf(context);
  try {
    final bytes = await ref.read(apiClientProvider).getBytes(f.path);
    final files = ref.read(fileSourceProvider);
    // A fetched file of any kind is shared or saved, never opened in a viewer.
    await (f.isOther ? files.share(f.name, bytes) : files.open(f.name, bytes));
  } on ApiException catch (e) {
    messenger?.showSnackBar(SnackBar(content: Text(e.message)));
  } on FileProblem catch (e) {
    messenger?.showSnackBar(SnackBar(content: Text(e.message)));
  }
}
