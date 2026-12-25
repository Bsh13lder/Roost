import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/chat/bot_markdown.dart';

// Owner, 2026-12-17: copying a command out of a bot's reply was hard (select,
// drag the handles). Every code block now has its own Copy button.

Future<List<String>> _clipboard(WidgetTester tester) async {
  final copied = <String>[];
  tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
    SystemChannels.platform,
    (call) async {
      if (call.method == 'Clipboard.setData') {
        copied.add((call.arguments as Map)['text'] as String);
      }
      return null;
    },
  );
  addTearDown(
    () => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      SystemChannels.platform,
      null,
    ),
  );
  return copied;
}

Future<void> _show(WidgetTester tester, String text) async {
  await tester.pumpWidget(
    ProviderScope(
      child: MaterialApp(
        home: Scaffold(body: SingleChildScrollView(child: BotMarkdown(text))),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('a code block copies exactly its command and says Copied', (tester) async {
    final copied = await _clipboard(tester);
    await _show(tester, 'Run this:\n\n```\nssh pi whoami\n```\n\nThen tell me.');

    await tester.tap(find.text('Copy'));
    await tester.pump();

    expect(copied, ['ssh pi whoami']);
    expect(find.text('Copied'), findsOneWidget);
    await tester.pump(const Duration(seconds: 3));
    expect(find.text('Copy'), findsOneWidget);
  });

  testWidgets('each code block has its own button and copies only itself', (tester) async {
    final copied = await _clipboard(tester);
    await _show(
      tester,
      '```bash\nmkdir -p ~/.ssh\nchmod 700 ~/.ssh\n```\n\nand\n\n```\nwhoami\n```',
    );

    expect(find.text('Copy'), findsNWidgets(2));
    await tester.tap(find.text('Copy').first);
    await tester.pump();
    expect(copied, ['mkdir -p ~/.ssh\nchmod 700 ~/.ssh']);
    await tester.pump(const Duration(seconds: 3));
  });

  testWidgets('plain words and inline code get no button', (tester) async {
    await _show(tester, 'Run `whoami` and tell me.');
    expect(find.text('Copy'), findsNothing);
  });
}
