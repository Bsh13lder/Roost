import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/providers.dart';
import 'package:roost_mobile/api/session_store.dart';
import 'package:roost_mobile/chat/cards/card_router.dart';
import 'package:roost_mobile/google/google_accounts_screen.dart';
import 'package:roost_mobile/google/mail_activity_line.dart';

import '../cards_test.dart' show cardMessage, pumpCard;
import '../fake_adapter.dart';
import '../settings/settings_test.dart' show pumpSettings, signedIn;

Map<String, Object?> _account({
  String id = 'g1',
  String name = 'Work',
  String state = 'ok',
  int? again,
  List<String> bots = const ['b1'],
}) =>
    {
      'id': id,
      'name': name,
      'email': 'ana@example.com',
      'gmail': true,
      'drive': true,
      'bot_ids': bots,
      'state': state,
      'sign_in_again_in_days': again,
    };

/// A tiny gateway: the overview, the bots, PATCH and DELETE.
class FakeGoogle {
  FakeGoogle(this.accounts);
  List<Map<String, Object?>> accounts;
  late final adapter = FakeAdapter(_answer);

  FakeReply _answer(RequestOptions o) {
    if (o.path == '/api/bots') {
      return FakeAdapter.json([
        {'id': 'b1', 'name': 'Gigs'},
        {'id': 'b2', 'name': 'Gela'},
      ]);
    }
    if (o.path == '/api/google') {
      return FakeAdapter.json({
        'app': {'client_id_hint': '123-…'},
        'redirect_uri': 'http://127.0.0.1:18800/api/google/callback',
        'accounts': accounts,
      });
    }
    if (o.method == 'PATCH') {
      accounts = [
        for (final a in accounts)
          if (o.path.endsWith(a['id'] as String))
            {...a, 'bot_ids': (o.data as Map)['bot_ids']}
          else
            a
      ];
      return FakeAdapter.json(accounts.first);
    }
    if (o.method == 'DELETE') {
      accounts = [
        for (final a in accounts)
          if (!o.path.endsWith(a['id'] as String)) a
      ];
      return FakeAdapter.json(null, status: 204);
    }
    return FakeAdapter.json({'detail': 'Not found'}, status: 404);
  }

  List<RequestOptions> of(String method) =>
      [for (final r in adapter.requests) if (r.method == method) r];
}

Future<void> _pump(WidgetTester tester, FakeAdapter adapter) async {
  final container = ProviderContainer(overrides: [
    sessionStoreProvider.overrideWithValue(MemorySessionStore()),
    httpAdapterProvider.overrideWithValue(adapter),
  ]);
  addTearDown(container.dispose);
  await tester.pumpWidget(UncontrolledProviderScope(
      container: container,
      child: const MaterialApp(home: GoogleAccountsScreen())));
  await tester.pumpAndSettle();
}

const _mail =
    '{"account_id":"g1","account":"Work","action":"archive","count":12,"undo":{"kind":"x"}}';

void main() {
  group('Google accounts screen', () {
    testWidgets('lists name, address, what is on and the state in words',
        (tester) async {
      final server = FakeGoogle([
        _account(),
        _account(id: 'g2', name: 'Home', state: 'expired'),
      ]);
      await _pump(tester, server.adapter);
      expect(find.text('Work'), findsOneWidget);
      expect(find.text('Home'), findsOneWidget);
      expect(find.textContaining('ana@example.com'), findsNWidgets(2));
      expect(find.textContaining('Gmail and Drive'), findsNWidgets(2));
      expect(find.text('Connected'), findsOneWidget);
      expect(find.text('Sign in again needed'), findsOneWidget);
    });

    testWidgets('says when a sign-in will need renewing', (tester) async {
      await _pump(tester, FakeGoogle([_account(again: 2)]).adapter);
      expect(find.text('Sign in again in 2 days'), findsOneWidget);
    });

    testWidgets('Add and Sign in again say to do it on the Mac',
        (tester) async {
      await _pump(
          tester, FakeGoogle([_account(state: 'expired')]).adapter);
      expect(find.text(googleMacLine), findsWidgets);
      expect(googleMacLine,
          'Do this on your Mac: Settings → Google accounts.');
      expect(find.text('Add an account'), findsOneWidget);
    });

    testWidgets('an empty list says so and still has the Mac line',
        (tester) async {
      await _pump(tester, FakeGoogle([]).adapter);
      expect(find.text('No Google accounts yet.'), findsOneWidget);
      expect(find.text(googleMacLine), findsOneWidget);
    });

    testWidgets('Which bots switches a bot on and sends the full list',
        (tester) async {
      final server = FakeGoogle([_account()]);
      await _pump(tester, server.adapter);
      await tester.tap(find.byKey(const Key('google-bots-g1')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Gela'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();
      expect(server.of('PATCH').single.data, {
        'bot_ids': ['b1', 'b2']
      });
    });

    testWidgets('Disconnect confirms in the app first, and Cancel keeps it',
        (tester) async {
      final server = FakeGoogle([_account()]);
      await _pump(tester, server.adapter);
      await tester.tap(find.byKey(const Key('google-disconnect-g1')));
      await tester.pumpAndSettle();
      expect(find.textContaining('Disconnect'), findsWidgets);
      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();
      expect(server.of('DELETE'), isEmpty);
      expect(find.text('Work'), findsOneWidget);
    });

    testWidgets('Disconnect then confirm deletes the account',
        (tester) async {
      final server = FakeGoogle([_account()]);
      await _pump(tester, server.adapter);
      await tester.tap(find.byKey(const Key('google-disconnect-g1')));
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(TextButton, 'Disconnect'));
      await tester.pumpAndSettle();
      expect(server.of('DELETE').single.path, '/api/google/accounts/g1');
      expect(find.text('Work'), findsNothing);
    });

    testWidgets('never uses the words OAuth, scope, token or API on screen',
        (tester) async {
      await _pump(tester, FakeGoogle([_account(state: 'expired', again: 1)]).adapter);
      for (final bad in ['OAuth', 'scope', 'token', 'IMAP', 'API']) {
        expect(find.textContaining(bad), findsNothing);
      }
    });

    testWidgets('Settings has a Google accounts row', (tester) async {
      await pumpSettings(tester, signedIn(), FakeGoogle([_account()]).adapter);
      expect(find.text('Google accounts'), findsOneWidget);
    });
  });

  group('mail_activity line', () {
    test('words match the server', () {
      expect(mailActivityText(_mail), 'Archived 12 emails · Work');
      expect(
          mailActivityText(
              '{"account":"Work","action":"trash","count":1,"undo":null}'),
          'Moved 1 email to the trash · Work');
      expect(
          mailActivityText(
              '{"account":"Work","action":"undo","count":3,"undid":"archive","undo":null}'),
          'Undid: Archived 3 emails · Work');
      expect(mailActivityText('nope'), 'Changed some emails');
    });

    testWidgets('shows the line with Undo that posts to the undo route',
        (tester) async {
      final adapter =
          await pumpCard(tester, cardMessage('mail_activity', _mail), (o) {
        expect(o.method, 'POST');
        expect(o.path, '/api/mail-activity/m-mail_activity/undo');
        return FakeAdapter.json({'id': 'x'});
      });
      expect(find.text('Archived 12 emails · Work'), findsOneWidget);
      await tester.tap(find.text('Undo'));
      await tester.pumpAndSettle();
      expect(adapter.requests, hasLength(1));
      expect(find.text('Undo'), findsNothing);
    });

    testWidgets('an Already undone refusal is said in plain words',
        (tester) async {
      await pumpCard(tester, cardMessage('mail_activity', _mail), (o) =>
          FakeAdapter.json({'detail': 'Already undone.'}, status: 409));
      await tester.tap(find.text('Undo'));
      await tester.pumpAndSettle();
      expect(find.text('Already undone.'), findsOneWidget);
      expect(find.text('Undo'), findsNothing);
    });

    testWidgets('a failed Undo (500) stays so it can be tried again, then success hides it',
        (tester) async {
      var calls = 0;
      await pumpCard(tester, cardMessage('mail_activity', _mail), (o) {
        calls++;
        return calls == 1
            ? FakeAdapter.json({'detail': 'Gmail did not answer.'}, status: 500)
            : FakeAdapter.json({'id': 'x'});
      });
      await tester.tap(find.text('Undo'));
      await tester.pumpAndSettle();
      expect(find.text('Undo'), findsOneWidget);
      expect(find.byType(Text).evaluate().isNotEmpty, isTrue);
      await tester.tap(find.text('Undo'));
      await tester.pumpAndSettle();
      expect(calls, 2);
      expect(find.text('Undo'), findsNothing);
    });

    testWidgets('a network failure keeps Undo', (tester) async {
      await pumpCard(tester, cardMessage('mail_activity', _mail),
          (o) => throw DioException.connectionError(requestOptions: o, reason: 'down'));
      await tester.tap(find.text('Undo'));
      await tester.pump(const Duration(seconds: 30)); // the client's own retry timers
      await tester.pumpAndSettle();
      expect(find.text('Undo'), findsOneWidget);
    });

    testWidgets('an already-undone or undo line has no Undo button',
        (tester) async {
      await pumpCard(
          tester,
          cardMessage('mail_activity',
              '{"account":"Work","action":"archive","count":2,"undo":null}'),
          (o) => FakeAdapter.json({}));
      expect(find.text('Archived 2 emails · Work'), findsOneWidget);
      expect(find.text('Undo'), findsNothing);
    });

    test('the router knows the kind', () {
      expect(cardFor(cardMessage('mail_activity', _mail)), isNotNull);
    });
  });
}
