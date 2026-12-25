import 'package:flutter_test/flutter_test.dart';
import 'package:roost_mobile/api/models.dart';
import 'package:roost_mobile/notify/alert_digest.dart';
import 'package:roost_mobile/notify/alert_rules.dart';

final t0 = DateTime.utc(2026, 11, 12, 9);

Alert reply(String id, String body, {String bot = 'b1'}) =>
    Alert(key: 'msg:$id', kind: AlertKind.reply, botId: bot, botName: 'Gigs', title: 'Gigs', body: body);

Alert report(String id, String headline, String body) => Alert(
    key: 'msg:$id', kind: AlertKind.report, botId: 'b1', botName: 'Gigs', title: 'Gigs: $headline', body: body);

Alert card(String id) =>
    Alert(key: 'card:$id', kind: AlertKind.needsOk, botId: 'b1', botName: 'Gigs', title: 'Gigs needs your OK', body: 'Tap');

void main() {
  test("a bot's first reply is a noisy single under the bot's own id", () {
    final out = foldAlert(null, reply('m1', 'Found two gigs'), t0);
    expect(out.card.quiet, isFalse);
    expect(out.card.lines, isEmpty);
    expect(out.card.title, 'Gigs');
    expect(out.card.body, 'Found two gigs');
    expect(out.card.id, digestIdFor('b1'));
    expect(out.state!.count, 1);
    expect(out.state!.noisyAt, t0);
  });

  test('a second reply inside the window folds into one quiet "N new" notification', () {
    final first = foldAlert(null, reply('m1', 'Found two gigs'), t0);
    final second = foldAlert(first.state, reply('m2', 'Sent the proposal'), t0.add(const Duration(minutes: 3)));
    expect(second.card.quiet, isTrue);
    expect(second.card.id, digestIdFor('b1'));
    expect(second.card.title, 'Gigs · 2 new');
    expect(second.card.body, 'Sent the proposal');
    expect(second.card.lines, ['Found two gigs', 'Sent the proposal']);
    expect(second.card.alert.key, 'msg:m2');
    // The window is counted from the alert that made noise, not the last quiet one.
    expect(second.state!.noisyAt, t0);
    expect(second.state!.count, 2);
  });

  test('after the window a reply is noisy again and starts a new digest', () {
    final first = foldAlert(null, reply('m1', 'one'), t0);
    final late = foldAlert(first.state, reply('m2', 'two'), t0.add(digestWindow));
    expect(late.card.quiet, isFalse);
    expect(late.card.lines, isEmpty);
    expect(late.card.title, 'Gigs');
    expect(late.state!.noisyAt, t0.add(digestWindow));
    expect(late.state!.count, 1);
  });

  test('a report folds too, as its headline and first line', () {
    final first = foldAlert(null, reply('m1', 'one'), t0);
    final out = foldAlert(first.state, report('m2', 'Plumber page changed', 'A slot opened'), t0.add(const Duration(minutes: 1)));
    expect(out.card.quiet, isTrue);
    expect(out.card.lines.last, 'Plumber page changed · A slot opened');
    expect(out.card.alert.kind, AlertKind.report);
  });

  test('an Ask card is never folded and leaves the digest alone', () {
    final first = foldAlert(null, reply('m1', 'one'), t0);
    final out = foldAlert(first.state, card('c1'), t0.add(const Duration(minutes: 1)));
    expect(out.card.quiet, isFalse);
    expect(out.card.id, card('c1').id);
    expect(out.card.title, 'Gigs needs your OK');
    expect(out.state, same(first.state));
    // The next reply still folds into the digest the card did not touch.
    final next = foldAlert(out.state, reply('m2', 'two'), t0.add(const Duration(minutes: 2)));
    expect(next.card.quiet, isTrue);
    expect(next.card.title, 'Gigs · 2 new');
  });

  test('reminders and options cards (needs OK) are never folded', () {
    final reminder = Alert(key: 'msg:r1', kind: AlertKind.reminder, botId: 'b1', title: 'Call Ana', body: '');
    final first = foldAlert(null, reply('m1', 'one'), t0);
    final out = foldAlert(first.state, reminder, t0.add(const Duration(seconds: 30)));
    expect(out.card.quiet, isFalse);
    expect(out.card.id, reminder.id);
    expect(isFoldable(AlertKind.needsOk), isFalse);
    expect(isFoldable(AlertKind.reminder), isFalse);
    expect(isFoldable(AlertKind.report), isTrue);
    expect(isFoldable(AlertKind.reply), isTrue);
  });

  test('with Combine off every reply is its own noisy notification', () {
    final first = foldAlert(null, reply('m1', 'one'), t0, combine: false);
    expect(first.card.id, reply('m1', 'one').id);
    final second = foldAlert(first.state, reply('m2', 'two'), t0.add(const Duration(minutes: 1)), combine: false);
    expect(second.card.quiet, isFalse);
    expect(second.card.id, reply('m2', 'two').id);
    expect(second.card.lines, isEmpty);
  });

  test('the digest keeps only the newest few lines but counts them all', () {
    var state = foldAlert(null, reply('m0', 'line 0'), t0).state;
    late Folded out;
    for (var i = 1; i <= digestLinesMax + 2; i++) {
      out = foldAlert(state, reply('m$i', 'line $i'), t0.add(Duration(seconds: i)));
      state = out.state;
    }
    expect(out.card.title, 'Gigs · ${digestLinesMax + 3} new');
    expect(out.card.lines.length, digestLinesMax);
    expect(out.card.lines.first, 'line 3');
    expect(out.card.lines.last, 'line ${digestLinesMax + 2}');
  });

  test("the card carries the newest alert's face and a tap payload for the bot", () {
    const look = Avatar(shape: 'mochi', color: '#8b5cf6');
    final first = foldAlert(null, reply('m1', 'one').withAvatar(look), t0);
    expect(first.card.alert.avatar, look);
    expect(first.card.alert.botId, 'b1');
  });

  test('a bot with no name is "A bot" in the digest title', () {
    const nameless = Alert(key: 'msg:m1', kind: AlertKind.reply, botId: 'b2', title: 'A bot', body: 'hi');
    final first = foldAlert(null, nameless, t0);
    final second = foldAlert(first.state, nameless, t0.add(const Duration(minutes: 1)));
    expect(second.card.title, 'A bot · 2 new');
  });

  group('AlertDigests', () {
    test('folds per bot and forgets a bot when its chat opens', () {
      var digests = const AlertDigests();
      final a = digests.fold(reply('m1', 'one'), t0);
      digests = a.digests;
      final b = digests.fold(reply('m2', 'two', bot: 'b2'), t0);
      digests = b.digests;
      expect(b.card.quiet, isFalse); // another bot: its own first alert
      final c = digests.fold(reply('m3', 'three'), t0.add(const Duration(minutes: 1)));
      expect(c.card.quiet, isTrue);
      digests = c.digests.forget('b1');
      final d = digests.fold(reply('m4', 'four'), t0.add(const Duration(minutes: 2)));
      expect(d.card.quiet, isFalse);
      expect(d.card.title, 'Gigs');
      // b2's digest was kept.
      final e = d.digests.fold(reply('m5', 'five', bot: 'b2'), t0.add(const Duration(minutes: 2)));
      expect(e.card.quiet, isTrue);
    });
  });
}
