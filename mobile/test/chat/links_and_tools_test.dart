import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/models.dart';
import 'package:roost_mobile/api/providers.dart';
import 'package:roost_mobile/api/session_store.dart';
import 'package:roost_mobile/chat/link_sheet.dart';
import 'package:roost_mobile/features/chat/message_view.dart';
import 'package:roost_mobile/platform/link_opener.dart';

import '../fake_adapter.dart';

// Owner, 2026-11-30: links in a bot's messages could not be opened or copied,
// and reply and reactions should feel like Grok's: tools under every reply,
// a reaction bar that pops, and a swipe to reply.
class _Opener implements LinkOpener {
  final opened = <String>[];

  @override
  Future<bool> open(String url) async {
    opened.add(url);
    return true;
  }
}

Message _bot(String body, {String id = 'm1'}) => Message(
  id: id,
  threadId: 't1',
  role: 'bot',
  body: body,
  seq: 3,
  createdAt: '2026-11-30T12:19:00+00:00',
  kind: 'text',
);

class _Calls {
  final reacted = <String?>[];
  final replied = <String>[];
}

Future<(_Opener, _Calls)> _pump(
  WidgetTester tester,
  Message m, {
  String? reaction,
}) async {
  final opener = _Opener();
  final calls = _Calls();
  final container = ProviderContainer(
    overrides: [
      sessionStoreProvider.overrideWithValue(MemorySessionStore()),
      httpAdapterProvider.overrideWithValue(
        FakeAdapter((o) => FakeAdapter.json([])),
      ),
      linkOpenerProvider.overrideWithValue(opener),
    ],
  );
  addTearDown(container.dispose);
  await tester.pumpWidget(
    UncontrolledProviderScope(
      container: container,
      child: MaterialApp(
        home: Scaffold(
          body: Padding(
            padding: const EdgeInsets.only(top: 120),
            child: MessageView(
              message: m,
              text: m.body,
              reaction: reaction,
              onReact: (_, key) => calls.reacted.add(key),
              onReply: (msg) => calls.replied.add(msg.id),
            ),
          ),
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
  return (opener, calls);
}

/// Taps a link as the markdown reports it (a selectable body draws its links
/// inside an editable text, which a test can't aim at by its words).
Future<void> _tapLink(WidgetTester tester, String text, String href) async {
  tester.widget<MarkdownBody>(find.byType(MarkdownBody)).onTapLink!(
    text,
    href,
    '',
  );
  await tester.pumpAndSettle();
}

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

void main() {
  test('only an absolute http(s) address with a host can be opened', () {
    expect(openableLink('https://example.com/a?b=1')?.host, 'example.com');
    expect(openableLink('http://example.com')?.host, 'example.com');
    expect(openableLink('javascript:alert(1)'), isNull);
    expect(openableLink('mailto:a@b.c'), isNull);
    expect(openableLink('/relative/path'), isNull);
    expect(openableLink(null), isNull);
  });

  testWidgets('a tapped link shows its real address and opens it', (
    tester,
  ) async {
    final (opener, _) = await _pump(
      tester,
      _bot('See [the booking](https://book.example.com/slot?id=7).'),
    );
    await _tapLink(tester, 'the booking', 'https://book.example.com/slot?id=7');
    expect(find.byKey(const Key('link-host')), findsOneWidget);
    expect(find.text('book.example.com'), findsOneWidget);
    expect(find.text('https://book.example.com/slot?id=7'), findsOneWidget);
    await tester.tap(find.byKey(const Key('link-open')));
    await tester.pumpAndSettle();
    expect(opener.opened, ['https://book.example.com/slot?id=7']);
  });

  testWidgets('Copy link copies the whole address', (tester) async {
    final copied = await _clipboard(tester);
    final (opener, _) = await _pump(
      tester,
      _bot('Here: https://s.example.org/x/y'),
    );
    await _tapLink(
      tester,
      'https://s.example.org/x/y',
      'https://s.example.org/x/y',
    );
    await tester.tap(find.byKey(const Key('link-copy')));
    await tester.pumpAndSettle();
    expect(copied, ['https://s.example.org/x/y']);
    expect(opener.opened, isEmpty);
    expect(find.text('Link copied'), findsOneWidget);
  });

  testWidgets('a link that is not a web address can only be copied', (
    tester,
  ) async {
    await _pump(tester, _bot('Run [this](javascript:alert(1)).'));
    await _tapLink(tester, 'this', 'javascript:alert(1)');
    expect(find.text('Not a web link'), findsOneWidget);
    expect(find.byKey(const Key('link-open')), findsNothing);
    expect(find.byKey(const Key('link-copy')), findsOneWidget);
  });

  testWidgets('a bare address in the words is a link too', (tester) async {
    await _pump(tester, _bot('Here: https://s.example.org/x/y'));
    final span = tester
        .widget<SelectableText>(find.byType(SelectableText))
        .textSpan!;
    final links = <String>[];
    span.visitChildren((s) {
      if (s is TextSpan && s.recognizer != null) links.add(s.toPlainText());
      return true;
    });
    expect(links, ['https://s.example.org/x/y']);
  });

  testWidgets('a bot reply shows Copy, Reply and React under it', (
    tester,
  ) async {
    final copied = await _clipboard(tester);
    final (_, calls) = await _pump(tester, _bot('Answer.'));
    await tester.tap(find.byKey(const Key('tool-copy-m1')));
    await tester.pumpAndSettle();
    expect(copied, ['Answer.']);
    await tester.tap(find.byKey(const Key('tool-reply-m1')));
    expect(calls.replied, ['m1']);
  });

  testWidgets('React opens the bar; a pick reacts and pops in', (tester) async {
    final (_, calls) = await _pump(tester, _bot('Answer.'));
    await tester.tap(find.byKey(const Key('tool-react-m1')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('reaction-bar')), findsOneWidget);
    await tester.tap(find.byKey(const Key('react-heart')));
    await tester.pumpAndSettle();
    expect(calls.reacted, ['heart']);
    expect(find.byKey(const Key('reaction-bar')), findsNothing);
  });

  testWidgets('the pill shows the tapback; picking it again clears it', (
    tester,
  ) async {
    final (_, calls) = await _pump(tester, _bot('Answer.'), reaction: 'heart');
    expect(find.byKey(const Key('tapback')), findsOneWidget);
    expect(find.text('❤️'), findsOneWidget);
    await tester.tap(find.byKey(const Key('tapback')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('react-heart')));
    await tester.pumpAndSettle();
    expect(calls.reacted, [null]);
  });

  testWidgets('a swipe to the right replies; a short one does not', (
    tester,
  ) async {
    final (_, calls) = await _pump(tester, _bot('Answer.'));
    await tester.drag(find.text('Answer.'), const Offset(30, 0));
    await tester.pumpAndSettle();
    expect(calls.replied, isEmpty);
    await tester.drag(find.text('Answer.'), const Offset(90, 0));
    await tester.pumpAndSettle();
    expect(calls.replied, ['m1']);
  });

  testWidgets('a streaming reply has no tools yet', (tester) async {
    final m = Message(
      id: 'live',
      threadId: 't1',
      role: 'bot',
      body: 'Typing',
      seq: 0,
      createdAt: '',
      kind: 'text',
    );
    await _pump(tester, m);
    expect(find.byKey(const Key('tool-copy-live')), findsNothing);
    expect(find.byKey(const Key('tool-react-live')), findsNothing);
  });
}
