import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/providers.dart';
import 'package:roost_mobile/api/session_store.dart';
import 'package:roost_mobile/chat/cards/skip_chips.dart';
import 'package:roost_mobile/chat/web_mark.dart';

import 'cards_test.dart' show cardMessage, pumpCard;
import 'fake_adapter.dart';

Map<String, dynamic> _skip({String state = 'open', bool mayAllow = true}) => {
  'id': 's1',
  'bot_id': 'g',
  'routine_id': mayAllow ? 'r1' : null,
  'source': mayAllow ? 'routine' : 'handoff',
  'title': 'Delete a task',
  'state': state,
  'tainted': true,
  'may_allow': mayAllow,
  'created_at': '2026-11-25T10:00:00+00:00',
};

const _report =
    '{"headline":"Morning","text":"All done.","routine_id":"r1","routine_name":"News","skip_ids":["s1"]}';
const _note =
    '{"skip_id":"s1","title":"Delete a task","text":"I skipped: Delete a task."}';

void main() {
  sendTests();
  testWidgets('a Report with skip_ids shows its chips and Do it posts /do', (
    tester,
  ) async {
    final adapter = await pumpCard(tester, cardMessage('report', _report), (o) {
      if (o.method == 'GET') {
        expect(o.uri.queryParameters['ids'], 's1');
        return FakeAdapter.json({
          'skips': [_skip()],
        });
      }
      expect(o.path, '/api/routine-skips/s1/do');
      return FakeAdapter.json({
        'skip': _skip(state: 'done'),
        'text': 'Deleted the task.',
      });
    });
    expect(find.text('Skipped: Delete a task'), findsOneWidget);
    expect(find.text('Do it'), findsOneWidget);
    expect(find.text('Always for this routine'), findsOneWidget);
    expect(find.text('Dismiss'), findsOneWidget);
    await tester.tap(find.text('Do it'));
    await tester.pumpAndSettle();
    expect(adapter.requests.where((r) => r.method == 'POST'), hasLength(1));
    expect(find.text('Do it'), findsNothing);
    expect(find.text('Done'), findsOneWidget);
    expect(find.text('Deleted the task.'), findsOneWidget);
  });

  testWidgets('Always is hidden for a handoff skip', (tester) async {
    await pumpCard(
      tester,
      cardMessage('report', _report),
      (o) => FakeAdapter.json({
        'skips': [_skip(mayAllow: false)],
      }),
    );
    expect(find.text('Do it'), findsOneWidget);
    expect(find.text('Always for this routine'), findsNothing);
  });

  testWidgets('a 409 reloads the chips', (tester) async {
    var answered = false;
    await pumpCard(tester, cardMessage('report', _report), (o) {
      if (o.method == 'GET') {
        return FakeAdapter.json({
          'skips': [_skip(state: answered ? 'dismissed' : 'open')],
        });
      }
      answered = true;
      return FakeAdapter.json({'detail': 'Already answered.'}, status: 409);
    });
    await tester.tap(find.text('Dismiss'));
    await tester.pumpAndSettle();
    expect(find.text('Dismissed'), findsOneWidget);
    expect(find.text('Do it'), findsNothing);
  });

  testWidgets("a 422 says Roost can't read it", (tester) async {
    await pumpCard(tester, cardMessage('report', _report), (o) {
      if (o.method == 'GET') {
        return FakeAdapter.json({'skips': [_skip()]});
      }
      return FakeAdapter.json({'detail': 'x'}, status: 422);
    });
    await tester.tap(find.text('Do it'));
    await tester.pumpAndSettle();
    expect(
      find.text("Roost can't read this change. Dismiss it."),
      findsOneWidget,
    );
    expect(find.text('Do it'), findsNothing);
    expect(find.text('Dismiss'), findsOneWidget);
  });

  testWidgets('the skip line in a chat draws its chips', (tester) async {
    await pumpCard(tester, cardMessage('skip_note', _note), (o) {
      return FakeAdapter.json({
        'skips': [_skip()],
      });
    });
    expect(find.text('I skipped: Delete a task.'), findsOneWidget);
    expect(find.text('Do it'), findsOneWidget);
    expect(find.text('Dismiss'), findsOneWidget);
  });

  testWidgets('a failed Do it shows the server text, stays, and does not reload',
      (tester) async {
    var changed = 0;
    await pumpChips(tester, onChanged: () => changed++, handler: (o) {
      return FakeAdapter.json({
        'skip': _skip(state: 'failed'),
        'text': 'The task was already gone.',
      });
    });
    await tester.tap(find.text('Do it'));
    await tester.pumpAndSettle();
    expect(find.text('The task was already gone.'), findsOneWidget);
    expect(changed, 0);
  });

  testWidgets('a failed reload after a 409 says so', (tester) async {
    await pumpChips(tester, handler: (o) {
      return o.method == 'GET'
          ? FakeAdapter.json({'detail': 'x'}, status: 500)
          : FakeAdapter.json({'detail': 'Already answered.'}, status: 409);
    });
    await tester.tap(find.text('Dismiss'));
    await tester.pumpAndSettle();
    expect(find.text(reloadFailedWords), findsOneWidget);
  });

  testWidgets('a tainted skip wears the web mark and a new skip updates',
      (tester) async {
    await pumpChips(tester, showTitle: true, handler: (o) => FakeAdapter.json({}));
    expect(find.byType(WebMark), findsOneWidget);
    expect(find.text('Skipped: Delete a task'), findsOneWidget);
    await pumpChips(tester,
        skip: {..._skip(), 'title': 'Other'},
        showTitle: true,
        handler: (o) => FakeAdapter.json({}));
    expect(find.text('Skipped: Other'), findsOneWidget);
  });

  testWidgets('a long skipped title sits under the web mark, not squeezed beside it',
      (tester) async {
    const long = 'Open a page about https://web.whatsapp.com/?';
    await pumpChips(tester,
        skip: {..._skip(), 'title': long},
        showTitle: true,
        handler: (o) => FakeAdapter.json({}));
    final mark = tester.getRect(find.byType(WebMark));
    final words = tester.getRect(find.text('Skipped: $long'));
    expect(words.top, greaterThanOrEqualTo(mark.bottom));   // its own line, below the mark
    expect(words.left, lessThanOrEqualTo(mark.left));        // starting at the same edge, full width
  });
}

const _sendRows = [
  {'key': 'site', 'label': 'Site', 'value': 'whatsapp.test', 'truncated': false},
  {'key': 'draft', 'label': 'Type a message', 'value': '<b>Hi</b> Francis', 'truncated': false},
  {'key': 'draft_2', 'label': 'Subject', 'value': 'Thursday', 'truncated': false},
  {'key': 'why', 'label': 'Why you see this', 'value': 'I wrote it', 'truncated': false},
];

void sendTests() {
  testWidgets('a skipped click shows what Do it would send, as plain text',
      (tester) async {
    await pumpChips(tester,
        skip: {..._skip(), 'rows': _sendRows, 'can_do': true},
        handler: (o) => FakeAdapter.json({}));
    expect(find.text('Type a message: <b>Hi</b> Francis'), findsOneWidget);
    expect(find.text('Subject: Thursday'), findsOneWidget);
    expect(find.textContaining('whatsapp.test'), findsNothing);
    expect(find.textContaining('I wrote it'), findsNothing);
    expect(find.text('Do it'), findsOneWidget);
  });

  testWidgets("a skip that can't run shows Not shown and only Dismiss",
      (tester) async {
    await pumpChips(tester,
        skip: {
          ..._skip(),
          'can_do': false,
          'rows': [
            {'key': 'draft', 'label': 'Message', 'value': 'Hi', 'truncated': false},
            {'key': 'drafts_cut', 'label': 'Not shown', 'value': 'More text.', 'truncated': false},
          ],
        },
        handler: (o) => FakeAdapter.json({}));
    expect(find.text('Message: Hi'), findsOneWidget);
    expect(find.text('Not shown: More text.'), findsOneWidget);
    expect(find.text('Do it'), findsNothing);
    expect(find.text('Always for this routine'), findsNothing);
    expect(find.text('Dismiss'), findsOneWidget);
  });

  testWidgets("a 409 on a skip that stays open shows the server's words",
      (tester) async {
    await pumpChips(tester, handler: (o) {
      return o.method == 'GET'
          ? FakeAdapter.json({'skips': [_skip()]})
          : FakeAdapter.json({'detail': 'This routine already has 20 allowances.'}, status: 409);
    });
    await tester.tap(find.text('Always for this routine'));
    await tester.pumpAndSettle();
    expect(find.text('This routine already has 20 allowances.'), findsOneWidget);
    expect(find.text('Do it'), findsOneWidget);
  });
}

Future<void> pumpChips(WidgetTester tester,
    {Map<String, dynamic>? skip,
    bool showTitle = false,
    VoidCallback? onChanged,
    required FakeHandler handler}) async {
  final container = ProviderContainer(overrides: [
    sessionStoreProvider.overrideWithValue(MemorySessionStore()),
    httpAdapterProvider.overrideWithValue(FakeAdapter(handler)),
  ]);
  addTearDown(container.dispose);
  await tester.pumpWidget(UncontrolledProviderScope(
    container: container,
    child: MaterialApp(
        home: Scaffold(
            body: SkipChips(
                skip: skip ?? _skip(),
                showTitle: showTitle,
                onChanged: onChanged))),
  ));
  await tester.pumpAndSettle();
}
