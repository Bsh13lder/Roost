import 'package:flutter/material.dart';
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../theme/accent.dart';
import '../theme/tokens.dart';
import 'code_block.dart';
import 'link_sheet.dart';

/// A bot's words as markdown, the one look every bot message shares (a reply
/// and a Report alike). No raw HTML is drawn and no image is ever fetched. A
/// tapped link opens the link sheet: its real address, Open and Copy link.
class BotMarkdown extends ConsumerWidget {
  const BotMarkdown(this.text, {super.key});
  final String text;

  @override
  Widget build(BuildContext context, WidgetRef ref) => MarkdownBody(
        data: text,
        selectable: true,
        builders: {'pre': CodeBlockBuilder()},
        imageBuilder: (uri, title, alt) => Text(
          alt ?? 'image',
          style: const TextStyle(color: Tokens.textFaint),
        ),
        onTapLink: (text, href, title) {
          if (href != null) showLinkSheet(context, ref, href);
        },
        styleSheet: MarkdownStyleSheet(
          p: const TextStyle(fontSize: Tokens.fsLead, color: Tokens.text),
          a: TextStyle(color: AccentColors.of(context).strong),
          code: const TextStyle(
            fontFamily: 'monospace',
            backgroundColor: Tokens.raised,
            fontSize: Tokens.fsBody,
          ),
          codeblockDecoration: BoxDecoration(
            color: Tokens.raised,
            borderRadius: BorderRadius.circular(Tokens.radiusSm),
          ),
        ),
      );
}
