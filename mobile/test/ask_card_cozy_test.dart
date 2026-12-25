import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/models.dart';
import 'package:roost_mobile/chat/cards/card_base.dart' show FailurePill;
import 'package:roost_mobile/features/chat/failure_fold.dart';

import 'cards_test.dart' show cardMessage, pumpCard;
import 'fake_adapter.dart';

// A 1x1 PNG.
const _png =
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==';

Map<String, dynamic> _upload({String state = 'open'}) => {
  'id': 'u1',
  'kind': 'ask',
  'state': state,
  'tainted': false,
  'session_offer': false,
  'steps': [
    {
      'tool': 'upload_picture',
      'topic': 'browsing',
      'title': 'Upload your photos to upwork.com?',
      'detail': 'Nothing else is sent.',
      'floor': 'commit_click',
      'tainted_basis': false,
      'session_offer': false,
      'crop': _png,
      'rows': [
        {'key': 'site', 'label': 'Site', 'value': 'upwork.com', 'truncated': false},
        {'key': 'picture_row', 'label': 'Picture', 'value': 'Picture 2 of 4 you sent in this chat', 'truncated': false},
      ],
      'diff': null,
    },
  ],
};

Message _notice(String id, String body) => Message(
  id: id,
  threadId: 't1',
  role: 'system',
  body: body,
  seq: 1,
  createdAt: '2026-12-06T10:00:00Z',
  kind: 'notice',
);

void main() {
  testWidgets('the upload card shows the picture, the site chip and two buttons',
      (tester) async {
    final card = _upload();
    await pumpCard(
      tester,
      cardMessage('approval',
          '{"card_id":"u1","kind":"ask","steps":["Upload your photos to upwork.com?"]}'),
      (o) => FakeAdapter.json(card),
    );
    expect(find.text('Upload your photos to upwork.com?'), findsOneWidget);
    expect(find.text('Needs your OK'), findsNothing);
    expect(find.byKey(const Key('site-chip')), findsOneWidget);
    expect(find.text('upwork.com'), findsOneWidget);
    expect(find.byType(Image), findsOneWidget);
    expect(base64Decode(_png), isNotEmpty);
    expect(find.text('Allow'), findsOneWidget);
    expect(find.text("Don't allow"), findsOneWidget);
    expect(find.text('2 of 4'), findsOneWidget);
    expect(find.textContaining('Always asks'), findsNothing);
    expect(find.textContaining('Picture 2 of 4'), findsNothing);
  });

  for (final (state, line) in [
    ('approved', 'You said yes: Upload your photos to upwork.com'),
    ('declined', 'You said no: Upload your photos to upwork.com'),
  ]) {
    testWidgets('an answered card ($state) is one pill', (tester) async {
      final card = _upload(state: state);
      await pumpCard(
        tester,
        cardMessage('approval', '{"card_id":"u1","kind":"ask","steps":[]}'),
        (o) => FakeAdapter.json(card),
      );
      expect(find.text(line), findsOneWidget);
      expect(find.text('Allow'), findsNothing);
    });
  }

  group('foldFailureLines', () {
    test('identical failures in a row become one with a count', () {
      const line = 'Nothing was uploaded: the page changed first.';
      final out = foldFailureLines([
        _notice('a', line),
        _notice('b', line),
        _notice('c', line),
        _notice('d', "It didn't run: the page moved."),
      ]);
      expect(out.items.map((i) => (i as Message).id), ['a', 'd']);
      expect(out.counts, {'a': 3});
    });

    test('a different line between breaks the run; ordinary notices stay', () {
      const line = "It didn't run: the page moved.";
      final out = foldFailureLines([
        _notice('a', line),
        _notice('x', 'Stopped.'),
        _notice('b', line),
        _notice('c', 'Stopped.'),
        _notice('d', 'Stopped.'),
      ]);
      expect(out.items, hasLength(5));
      expect(out.counts, isEmpty);
    });
  });

  testWidgets('a failure pill shows its count', (tester) async {
    await tester.pumpWidget(MaterialApp(
        home: Scaffold(body: FailurePill('Nothing was uploaded: the page changed first.', count: 4))));
    expect(find.text('×4'), findsOneWidget);
    expect(find.byIcon(Icons.error_outline_rounded), findsOneWidget);
  });
}
