import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';
// ignore: depend_on_referenced_packages
import 'package:markdown/markdown.dart' as md;

import '../theme/tokens.dart';

/// How long the button reads "Copied" before it reads "Copy" again.
const codeCopiedFor = Duration(seconds: 2);

/// A code block in a bot's words, drawn with its own Copy button (owner,
/// 2026-12-17: copying a command meant selecting it and dragging handles).
class CodeBlockBuilder extends MarkdownElementBuilder {
  @override
  bool isBlockElement() => true;

  @override
  Widget? visitElementAfterWithContext(
    BuildContext context,
    md.Element element,
    TextStyle? preferredStyle,
    TextStyle? parentStyle,
  ) {
    final code = element.textContent.replaceFirst(RegExp(r'\n+$'), '');
    return CodeBlock(code: code, style: preferredStyle);
  }
}

class CodeBlock extends StatefulWidget {
  const CodeBlock({super.key, required this.code, this.style});
  final String code;
  final TextStyle? style;

  @override
  State<CodeBlock> createState() => _CodeBlockState();
}

class _CodeBlockState extends State<CodeBlock> {
  bool _copied = false;
  Timer? _reset;

  @override
  void dispose() {
    _reset?.cancel();
    super.dispose();
  }

  Future<void> _copy() async {
    await Clipboard.setData(ClipboardData(text: widget.code));
    if (!mounted) return;
    setState(() => _copied = true);
    _reset?.cancel();
    _reset = Timer(codeCopiedFor, () {
      if (mounted) setState(() => _copied = false);
    });
  }

  @override
  Widget build(BuildContext context) => Container(
        width: double.infinity,
        margin: const EdgeInsets.symmetric(vertical: Tokens.space1),
        decoration: BoxDecoration(
          color: Tokens.raised,
          borderRadius: BorderRadius.circular(Tokens.radiusSm),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Align(
              alignment: Alignment.centerRight,
              child: TextButton.icon(
                onPressed: _copy,
                icon: Icon(_copied ? Icons.check : Icons.copy, size: 16),
                label: Text(_copied ? 'Copied' : 'Copy'),
              ),
            ),
            SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.fromLTRB(Tokens.space3, 0, Tokens.space3, Tokens.space3),
              child: SelectableText(
                widget.code,
                style: (widget.style ?? const TextStyle()).copyWith(
                  fontFamily: 'monospace',
                  fontSize: Tokens.fsBody,
                  color: Tokens.text,
                  backgroundColor: Colors.transparent,
                ),
              ),
            ),
          ],
        ),
      );
}
