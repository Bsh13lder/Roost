import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/providers.dart';
import 'package:roost_mobile/api/session_store.dart';
import 'package:roost_mobile/chat/cards/purchase_fields.dart';
import 'package:roost_mobile/profile/approval_card.dart';
import 'package:roost_mobile/profile/bot_detail.dart';
import 'package:roost_mobile/purchases/purchases_repo.dart';
import 'package:roost_mobile/purchases/spend_limit_tile.dart';

import 'cards_test.dart' show cardMessage, pumpCard;
import 'chat_mode_test.dart' show botJson;
import 'fake_adapter.dart';
import 'settings/settings_test.dart' show pumpSettings, signedIn;

// Buy on your word (owner, 2026-12-10), the phone: Settings → Spend limit, the Purchase card's Up to, the
// Permissions card's buying line and the quiet "Bought on …" line. The same four groups as web/tests/purchases.test.tsx.

/// The limit route as a tiny fake: GET says the limit, PUT stores what it was sent (or answers [refusal]).
class FakeLimit {
  FakeLimit(this.stored, {this.refusal, this.broken = false, Map<String, Object?>? bot})
      : _bot = bot ?? botJson();

  final Map<String, Object?> _bot;

  Object? stored;
  final String? refusal;
  final bool broken;
  late final adapter = FakeAdapter(_answer);

  FakeReply _answer(RequestOptions o) {
    if (o.path == '/api/bots/b1') return FakeAdapter.json(_bot);
    if (o.path != spendLimitPath) {
      return FakeAdapter.json({'detail': 'Not found'}, status: 404);
    }
    if (broken) {
      return FakeAdapter.json({'detail': 'Roost had a problem.'}, status: 500);
    }
    if (o.method == 'PUT') {
      if (refusal != null) {
        return FakeAdapter.json({'detail': refusal}, status: 422);
      }
      stored = (o.data as Map)['limit'];
    }
    return FakeAdapter.json({'limit': stored});
  }

  List<RequestOptions> get puts =>
      [for (final r in adapter.requests) if (r.method == 'PUT') r];
}

Future<void> pumpWidgetWith(
    WidgetTester tester, FakeAdapter adapter, Widget child) async {
  final container = ProviderContainer(overrides: [
    sessionStoreProvider.overrideWithValue(MemorySessionStore()),
    httpAdapterProvider.overrideWithValue(adapter),
  ]);
  addTearDown(container.dispose);
  await tester.pumpWidget(UncontrolledProviderScope(
    container: container,
    child: MaterialApp(
        home: Scaffold(body: SingleChildScrollView(child: child))),
  ));
  await tester.pumpAndSettle();
}

const _field = Key('spend-limit');
const _upTo = Key('purchase-up-to');
String _typed(WidgetTester tester, Key key) =>
    tester.widget<TextField>(find.byKey(key)).controller!.text;

Map<String, dynamic> _card(Object? purchase) => {
      'id': 'p1',
      'kind': 'ask',
      'state': 'open',
      'tainted': false,
      'session_offer': false,
      'purchase': purchase,
      'steps': [
        {
          'tool': 'click',
          'topic': 'browsing',
          'title': 'Buy 10 credits on shop.test',
          'detail': '',
          'floor': 'spend',
          'tainted_basis': false,
          'session_offer': false,
          'rows': const [],
          'diff': null,
        },
      ],
    };

const _message = '{"card_id":"p1","kind":"ask","steps":["Buy 10 credits"]}';

/// Serves the card; an answer is kept in [posted] and closes it, or is refused with [refusal] (a 422).
FakeHandler _cardServer(Map<String, dynamic> card, List<Object?> posted,
        {String? refusal}) =>
    (o) {
      if (o.method == 'GET') return FakeAdapter.json(card);
      posted.add(o.data);
      if (refusal != null) {
        return FakeAdapter.json({'detail': refusal}, status: 422);
      }
      final yes = (o.data as Map)['answer'] == 'yes';
      return FakeAdapter.json(
          {...card, 'state': yes ? 'approved' : 'declined'});
    };

void main() {
  group('Settings: Spend limit', () {
    testWidgets('loads the limit and saves a new one', (tester) async {
      final server = FakeLimit(50);
      await pumpWidgetWith(tester, server.adapter, const SpendLimitGroup());
      expect(find.text('Spend limit'), findsOneWidget);
      expect(_typed(tester, _field), '50');
      expect(find.text('Save'), findsNothing);

      await tester.enterText(find.byKey(_field), '20');
      await tester.pump();
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();

      expect(server.puts.single.data, {'limit': 20});
      expect(find.text('Save'), findsNothing);
      expect(_typed(tester, _field), '20');
    });

    testWidgets("says the server's refusal and keeps what you typed",
        (tester) async {
      const refusal = 'The spend limit must be between 0 and 100000.';
      final server = FakeLimit(50, refusal: refusal);
      await pumpWidgetWith(tester, server.adapter, const SpendLimitGroup());
      await tester.enterText(find.byKey(_field), '999999');
      await tester.pump();
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();
      expect(find.text(refusal), findsOneWidget);
      expect(_typed(tester, _field), '999999');
    });

    testWidgets('refuses words without asking the server', (tester) async {
      final server = FakeLimit(50);
      await pumpWidgetWith(tester, server.adapter, const SpendLimitGroup());
      await tester.enterText(find.byKey(_field), 'lots');
      await tester.pump();
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();
      expect(find.text(spendLimitNotANumber), findsOneWidget);
      expect(spendLimitNotANumber, 'Type a number from 0 to 100000.');
      expect(server.puts, isEmpty);
    });

    testWidgets("says so when the limit can't be loaded", (tester) async {
      final server = FakeLimit(50, broken: true);
      await pumpWidgetWith(tester, server.adapter, const SpendLimitGroup());
      expect(find.textContaining('Roost had a problem'), findsOneWidget);
      expect(tester.widget<TextField>(find.byKey(_field)).enabled, isFalse);
    });

    testWidgets('Settings has the Spend limit row with the saved limit',
        (tester) async {
      await pumpSettings(tester, signedIn(), FakeLimit(50).adapter);
      await tester.dragUntilVisible(find.byKey(_field), find.byType(ListView),
          const Offset(0, -100));
      expect(find.text('Spend limit'), findsOneWidget);
      expect(find.text(spendLimitNote), findsOneWidget);
      expect(_typed(tester, _field), '50');
    });

    testWidgets('a limit that is not a number is not shown as one',
        (tester) async {
      final server = FakeLimit('fifty');
      await pumpWidgetWith(tester, server.adapter, const SpendLimitGroup());
      expect(find.text(spendLimitUnread), findsOneWidget);
      expect(_typed(tester, _field), '');
    });
  });

  group('The Purchase card', () {
    testWidgets(
        'shows the site, the amount and Up to, and Allow sends the edited Up to',
        (tester) async {
      final posted = <Object?>[];
      final card = _card({'host': 'shop.test', 'amount': '€12', 'up_to': 12});
      final adapter = await pumpCard(tester,
          cardMessage('approval', _message), _cardServer(card, posted));
      expect(find.bySemanticsLabel(RegExp('^Purchase card')), findsOneWidget);
      expect(find.text('shop.test'), findsOneWidget);
      expect(find.text('€12'), findsOneWidget);
      expect(find.text('Up to'), findsOneWidget);
      expect(_typed(tester, _upTo), '12');
      expect(
          tester.widget<Text>(find.byKey(const Key('purchase-currency'))).data,
          '€');

      await tester.enterText(find.byKey(_upTo), '30');
      await tester.tap(find.text('Allow'));
      await tester.pumpAndSettle();

      expect(adapter.requests.last.path, '/api/approvals/p1/answer');
      expect(posted, [
        {'answer': 'yes', 'up_to': 30},
      ]);
      expect(find.text('You said yes: Buy 10 credits on shop.test'),
          findsOneWidget);
    });

    testWidgets("says Amount not shown when the page's amount wasn't read",
        (tester) async {
      final posted = <Object?>[];
      final card = _card({'host': 'shop.test', 'amount': '', 'up_to': null});
      await pumpCard(tester, cardMessage('approval', _message),
          _cardServer(card, posted));
      expect(find.text('Amount not shown'), findsOneWidget);
      expect(_typed(tester, _upTo), '');
      expect(find.byKey(const Key('purchase-currency')), findsNothing);
      await tester.tap(find.text('Allow'));
      await tester.pumpAndSettle();
      // No Up to typed: the server's default.
      expect(posted, [
        {'answer': 'yes'},
      ]);
    });

    testWidgets(
        "a card whose Allow carries nothing (a routine's) shows the site and amount but no Up to",
        (tester) async {
      final posted = <Object?>[];
      final card = _card(
          {'host': 'shop.test', 'amount': '€12', 'up_to': 12, 'carries': false});
      await pumpCard(tester, cardMessage('approval', _message),
          _cardServer(card, posted));
      expect(find.bySemanticsLabel(RegExp('^Purchase card')), findsOneWidget);
      expect(find.text('shop.test'), findsOneWidget);
      expect(find.text('€12'), findsOneWidget);
      expect(find.byKey(_upTo), findsNothing);
      expect(find.text('Up to'), findsNothing);
      await tester.tap(find.text('Allow'));
      await tester.pumpAndSettle();
      expect(posted, [
        {'answer': 'yes'},
      ]);
    });

    testWidgets("Don't allow answers no, with no Up to", (tester) async {
      final posted = <Object?>[];
      final card =
          _card({'host': 'shop.test', 'amount': r'$12.00', 'up_to': 12});
      await pumpCard(tester, cardMessage('approval', _message),
          _cardServer(card, posted));
      await tester.tap(find.text("Don't allow"));
      await tester.pumpAndSettle();
      expect(posted, [
        {'answer': 'no'},
      ]);
    });

    testWidgets('a refused Up to (422) is said on the card, which stays open',
        (tester) async {
      const refusal = "Up to can't be less than the amount.";
      final posted = <Object?>[];
      final card = _card({'host': 'shop.test', 'amount': '€12', 'up_to': 12});
      await pumpCard(tester, cardMessage('approval', _message),
          _cardServer(card, posted, refusal: refusal));
      await tester.enterText(find.byKey(_upTo), '5');
      await tester.tap(find.text('Allow'));
      await tester.pumpAndSettle();
      expect(find.text(refusal), findsOneWidget);
      expect(_typed(tester, _upTo), '5');
      expect(tester.widget<TextField>(find.byKey(_upTo)).enabled, isTrue);

      // Still usable: a second Allow goes out with the new number.
      await tester.enterText(find.byKey(_upTo), '15');
      await tester.tap(find.text('Allow'));
      await tester.pumpAndSettle();
      expect(posted, [
        {'answer': 'yes', 'up_to': 5},
        {'answer': 'yes', 'up_to': 15},
      ]);
    });

    testWidgets(
        'an Up to that is not a number is refused on the card, and nothing is sent',
        (tester) async {
      final posted = <Object?>[];
      final card = _card({'host': 'shop.test', 'amount': '€12', 'up_to': 12});
      await pumpCard(tester, cardMessage('approval', _message),
          _cardServer(card, posted));
      for (final bad in ['plenty', '-3', 'NaN', '1e3', '1.2.3']) {
        await tester.enterText(find.byKey(_upTo), bad);
        await tester.tap(find.text('Allow'));
        await tester.pumpAndSettle();
        expect(find.text(upToNotANumber), findsOneWidget, reason: bad);
      }
      expect(upToNotANumber, 'Type a number for Up to, like 30.');
      expect(posted, isEmpty);
    });

    testWidgets('a card that is not a purchase is unchanged', (tester) async {
      final posted = <Object?>[];
      await pumpCard(tester, cardMessage('approval', _message),
          _cardServer(_card(null), posted));
      expect(find.bySemanticsLabel(RegExp('^Purchase card')), findsNothing);
      expect(find.byKey(_upTo), findsNothing);
      await tester.tap(find.text('Allow'));
      await tester.pumpAndSettle();
      expect(posted, [
        {'answer': 'yes'},
      ]);
    });

    testWidgets('a Pay card stays a Pay card', (tester) async {
      final card = {
        ..._card({'host': 'shop.test', 'amount': '€12', 'up_to': 12}),
        'pay': true,
      };
      await pumpCard(tester, cardMessage('approval', _message), (o) {
        if (o.path.endsWith('/pay')) {
          return FakeAdapter.json(
              {'parts': const [], 'refusal': '', 'cards': const []});
        }
        return FakeAdapter.json(card);
      });
      expect(find.text('Ready to pay'), findsOneWidget);
      expect(find.byKey(_upTo), findsNothing);
    });

    test('reads the currency as the page wrote it, and Up to with a comma or a dot',
        () {
      expect(currencyOf('€12'), (sign: '€', before: true));
      expect(currencyOf('1.234,56 €'), (sign: '€', before: false));
      expect(currencyOf('12 USD'), (sign: 'USD', before: false));
      expect(currencyOf(''), isNull);
      expect(currencyOf('12'), isNull);
      expect(readUpTo('30'), 30);
      expect(readUpTo(' 12,5 '), 12.5);
      expect(readUpTo('12.50'), 12.5);
      expect(readUpTo(''), isNull);
      expect(readUpTo('   '), isNull);
      for (final bad in ['plenty', '-3', '+3', 'NaN', 'Infinity', '1e3', '.5', '5.', '1,2,3', '0x10']) {
        expect(readUpTo(bad)!.isNaN, isTrue, reason: bad);
      }
      expect(plainNumber(30.0), '30');
      expect(plainNumber(12.5), '12.5');
      expect(plainNumber(12), '12');
    });
  });

  group('Permissions: the buying line', () {
    Widget host() => Consumer(builder: (_, ref, _) {
          final detail = ref.watch(botDetailProvider('b1')).valueOrNull;
          return detail == null ? const SizedBox() : ApprovalCard(bot: detail);
        });

    const onYourWord =
        'In your chat, a purchase you ask for runs if it costs up to €50; above that it asks once.';
    const always = 'Always asks before buying.';

    testWidgets(
        'says when a purchase runs on your word: Just do it, a Linux computer, websites not on Ask me first',
        (tester) async {
      await pumpWidgetWith(tester, FakeLimit(50).adapter, host());
      expect(find.text('Always asks'), findsOneWidget);
      expect(find.text(onYourWord), findsOneWidget);
      expect(find.text(always), findsNothing);
    });

    testWidgets('says it always asks when the limit is 0', (tester) async {
      await pumpWidgetWith(tester, FakeLimit(0).adapter, host());
      expect(find.text(always), findsOneWidget);
      expect(find.textContaining('a purchase you ask for'), findsNothing);
    });

    for (final (name, bot) in [
      ('Ask me first', botJson(mode: 'ask')),
      ('Show me a plan', botJson(mode: 'plan')),
      ('On websites: Ask me first', botJson(topics: ['browsing'])),
      ('a Mac Brave bot', botJson(computer: 'mac_brave')),
    ]) {
      testWidgets('says it always asks for $name', (tester) async {
        await pumpWidgetWith(tester, FakeLimit(50, bot: bot).adapter, host());
        expect(find.text(always), findsOneWidget);
        expect(find.textContaining('a purchase you ask for'), findsNothing);
      });
    }

    test('the rule and the words are the web\'s', () {
      expect(buysOnYourWord(mode: 'auto_edit', askTopics: const ['files'], computer: 'linux', limit: 50), isTrue);
      expect(buysOnYourWord(mode: 'auto_edit', askTopics: const [], computer: 'linux', limit: 0), isFalse);
      expect(buyingLine(true, 12.5),
          'In your chat, a purchase you ask for runs if it costs up to €12.5; above that it asks once.');
      expect(buyingLine(false, 50), always);
    });

    testWidgets("leaves the line out when the limit can't be read",
        (tester) async {
      await pumpWidgetWith(
          tester, FakeLimit(50, broken: true).adapter, host());
      expect(find.text('Always asks'), findsOneWidget);
      expect(find.textContaining('a purchase you ask for'), findsNothing);
      expect(find.text(always), findsNothing);
    });
  });

  group('The bought line', () {
    testWidgets('draws a purchase_line as one quiet line, no card',
        (tester) async {
      const body = 'Bought on shop.test · €12 · on your word';
      final adapter = await pumpCard(
          tester,
          cardMessage('purchase_line', body),
          (_) => FakeAdapter.json({}));
      expect(find.text(body), findsOneWidget);
      expect(find.byType(FilledButton), findsNothing);
      expect(adapter.requests, isEmpty);
    });
  });

  group('The phone road lines', () {
    const lines = {
      'relay_down':
          "Your phone's private road to Roost is down. Tailscale still works.",
      'relay_up': "Your phone's private road to Roost is back.",
    };
    for (final entry in lines.entries) {
      testWidgets('draws a ${entry.key} line as one quiet line, no card',
          (tester) async {
        final adapter = await pumpCard(tester,
            cardMessage(entry.key, entry.value), (_) => FakeAdapter.json({}));
        expect(find.text(entry.value), findsOneWidget);
        expect(find.byType(FilledButton), findsNothing);
        expect(adapter.requests, isEmpty);
      });
    }
  });
}
