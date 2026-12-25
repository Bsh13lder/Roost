import 'package:flutter/foundation.dart';

import 'alert_rules.dart';

/// How long after a bot's last loud alert its further quiet alerts fold into
/// one silent notification (owner, 2026-11-12: "one message if several were
/// collected, like Grok").
const digestWindow = Duration(minutes: 10);

/// How many of a digest's newest lines the notification lists.
const digestLinesMax = 5;

/// The kinds that fold. Ask, Stuck, sign-in and options cards (`needsOk`) and
/// your task reminders always alert on their own.
bool isFoldable(AlertKind kind) => kind == AlertKind.report || kind == AlertKind.reply;

/// The one notification id a bot's foldable alerts share.
int digestIdFor(String botId) => alertIdFor('bot:$botId');

/// What the phone shows for one alert: a single, or the bot's digest updated
/// quietly. The presenter renders exactly this.
@immutable
class AlertCard {
  const AlertCard({
    required this.id,
    required this.alert,
    required this.title,
    required this.body,
    this.lines = const [],
    this.quiet = false,
  });

  /// A single alert as today, under its own id.
  AlertCard.single(Alert alert) : this(id: alert.id, alert: alert, title: alert.title, body: alert.body);

  /// The notification id: the alert's own, or the bot's shared one.
  final int id;

  /// The newest alert: its kind (the channel), bot, face and tap payload.
  final Alert alert;
  final String title, body;

  /// The digest's newest lines, oldest first; empty for a single.
  final List<String> lines;

  /// Posted silently: no new sound or vibration.
  final bool quiet;

  int get count => lines.isEmpty ? 1 : lines.length;
}

/// One bot's digest: when it last made noise, and what folded since.
@immutable
class BotDigest {
  const BotDigest({required this.noisyAt, required this.lines, required this.count});

  /// The time of the alert that made noise; the window runs from here.
  final DateTime noisyAt;

  /// The newest lines, oldest first, at most [digestLinesMax].
  final List<String> lines;

  /// Every alert folded since [noisyAt], the loud one included.
  final int count;

  BotDigest withLine(String line) => BotDigest(
        noisyAt: noisyAt,
        lines: [...lines, line].sublist(lines.length + 1 > digestLinesMax ? 1 : 0),
        count: count + 1,
      );
}

/// What came out of folding one alert: the card to show and the bot's new state.
@immutable
class Folded {
  const Folded(this.card, this.state);
  final AlertCard card;

  /// The bot's digest after this alert; null when nothing is kept.
  final BotDigest? state;
}

/// The one line an alert takes in a digest: a report's headline and first
/// line, else the body.
String digestLine(Alert a) {
  final prefix = '${a.botName}: ';
  final headline = a.kind == AlertKind.report && a.title.startsWith(prefix) ? a.title.substring(prefix.length) : '';
  if (headline.isEmpty || a.body.isEmpty) return headline.isEmpty ? a.body : headline;
  return '$headline · ${a.body}';
}

/// Folds [alert] into [previous] (the bot's digest so far, or null) at [now]:
/// the first foldable alert, or one after the window, is loud and starts a
/// new digest; a later one within the window updates that digest quietly.
/// An alert that never folds is a loud single and leaves the digest alone.
Folded foldAlert(BotDigest? previous, Alert alert, DateTime now, {bool combine = true}) {
  if (!combine || !isFoldable(alert.kind)) return Folded(AlertCard.single(alert), previous);
  final line = digestLine(alert);
  final open = previous != null && now.difference(previous.noisyAt) < digestWindow;
  if (!open) {
    final fresh = BotDigest(noisyAt: now, lines: [line], count: 1);
    final card = AlertCard(id: digestIdFor(alert.botId), alert: alert, title: alert.title, body: alert.body);
    return Folded(card, fresh);
  }
  final next = previous.withLine(line);
  final name = alert.botName.isEmpty ? 'A bot' : alert.botName;
  final card = AlertCard(
    id: digestIdFor(alert.botId),
    alert: alert,
    title: '$name · ${next.count} new',
    body: line,
    lines: next.lines,
    quiet: true,
  );
  return Folded(card, next);
}

/// A fold's result together with every bot's digests after it.
@immutable
class DigestsFolded {
  const DigestsFolded(this.card, this.digests);
  final AlertCard card;
  final AlertDigests digests;
}

/// Every bot's digest, replaced as a whole on each change (never mutated).
@immutable
class AlertDigests {
  const AlertDigests([this._byBot = const {}]);

  final Map<String, BotDigest> _byBot;

  DigestsFolded fold(Alert alert, DateTime now, {bool combine = true}) {
    final out = foldAlert(_byBot[alert.botId], alert, now, combine: combine);
    final state = out.state;
    final next = state == null
        ? ({..._byBot}..remove(alert.botId))
        : {..._byBot, alert.botId: state};
    return DigestsFolded(out.card, AlertDigests(Map.unmodifiable(next)));
  }

  /// The bot's chat was opened: its next alert is loud again.
  AlertDigests forget(String botId) =>
      _byBot.containsKey(botId) ? AlertDigests(Map.unmodifiable({..._byBot}..remove(botId))) : this;
}
