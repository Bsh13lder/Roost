import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../platform/link_opener.dart';
import '../theme/tokens.dart';

/// Only an absolute http(s) address with a host is a link a chat may open
/// (the web's `lib/linkHost.ts` rule); anything else can only be copied.
Uri? openableLink(String? href) {
  final uri = href == null ? null : Uri.tryParse(href.trim());
  if (uri == null || uri.host.isEmpty) return null;
  return uri.scheme == 'https' || uri.scheme == 'http' ? uri : null;
}

/// A tapped link in a bot's words: the sheet names the link's real site and
/// its whole address (never only the words the bot chose for it), with Open
/// (a browser tab over Roost) and Copy link.
Future<void> showLinkSheet(BuildContext context, WidgetRef ref, String href) {
  final uri = openableLink(href);
  final address = uri?.toString() ?? href;
  return showModalBottomSheet<void>(
    context: context,
    builder: (sheet) => SafeArea(
      child: Padding(
        padding: const EdgeInsets.all(Tokens.space4),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              uri?.host ?? 'Not a web link',
              key: const Key('link-host'),
              style: const TextStyle(
                fontSize: Tokens.fsLead,
                fontWeight: FontWeight.w600,
              ),
            ),
            const SizedBox(height: Tokens.space1),
            SelectableText(
              address,
              key: const Key('link-address'),
              style: const TextStyle(
                color: Tokens.textSecondary,
                fontSize: Tokens.fsLabel,
              ),
            ),
            const SizedBox(height: Tokens.space3),
            Row(
              children: [
                if (uri != null)
                  FilledButton.icon(
                    key: const Key('link-open'),
                    icon: const Icon(Icons.open_in_new_rounded, size: 18),
                    label: const Text('Open'),
                    onPressed: () async {
                      final opened = await ref
                          .read(linkOpenerProvider)
                          .open(address);
                      if (sheet.mounted) Navigator.pop(sheet);
                      if (!opened && context.mounted) {
                        _say(
                          context,
                          "Couldn't open it. Copy the link instead.",
                        );
                      }
                    },
                  ),
                const SizedBox(width: Tokens.space2),
                OutlinedButton.icon(
                  key: const Key('link-copy'),
                  icon: const Icon(Icons.copy_rounded, size: 18),
                  label: const Text('Copy link'),
                  onPressed: () async {
                    await Clipboard.setData(ClipboardData(text: address));
                    if (sheet.mounted) Navigator.pop(sheet);
                    if (context.mounted) _say(context, 'Link copied');
                  },
                ),
              ],
            ),
          ],
        ),
      ),
    ),
  );
}

void _say(BuildContext context, String words) => ScaffoldMessenger.maybeOf(
  context,
)?.showSnackBar(SnackBar(content: Text(words)));
