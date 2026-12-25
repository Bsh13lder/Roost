import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../api/api_client.dart';
import '../api/api_error.dart';
import '../api/providers.dart';

/// Buy on your word (owner, 2026-12-10; roost/purchases/): the account's spend limit and the words around it.
const spendLimitPath = '/api/purchases/limit';

const spendLimitTitle = 'Spend limit';
const spendLimitSign = '€'; // the limit is a plain number shown in euros
const spendLimitMax = 100000; // the server's bounds (roost/purchases/constants.py)
const spendLimitNote =
    'The most one purchase may cost when you ask a bot to buy. 0 means it always asks first.';
const spendLimitNotANumber = 'Type a number from 0 to $spendLimitMax.';
const spendLimitSave = 'Save';
const spendLimitUnread = "Roost couldn't read the spend limit.";
const alwaysAsksBeforeBuying = 'Always asks before buying.';
const _buyingMode = 'auto_edit'; // Just do it: Ask me first and Show me a plan keep every card
const _buyingAskTopic = 'browsing'; // On websites on Ask me first keeps every card too
const _buyingComputer = 'linux'; // only a bot on its Linux computer clicks on pages

/// How many characters a money box takes (the Spend limit and a Purchase card's Up to).
const moneyBoxMaxChars = 12;

/// Whether a purchase you ask for can run with no card for a bot (roost/purchases/gate.py; the web's
/// buysOnYourWord is the same rule).
bool buysOnYourWord(
        {required String mode,
        required List<String> askTopics,
        required String computer,
        required num limit}) =>
    mode == _buyingMode &&
    !askTopics.contains(_buyingAskTopic) &&
    computer == _buyingComputer &&
    limit > 0;

/// The Permissions card's buying line: the limit only where buying on your word [applies].
String buyingLine(bool applies, num limit) => applies
    ? 'In your chat, a purchase you ask for runs if it costs up to '
        '$spendLimitSign${plainNumber(limit)}; above that it asks once.'
    : alwaysAsksBeforeBuying;

final _plainMoney = RegExp(r'^\d+([.,]\d+)?$');

/// What you typed in a money box: a number (a comma or a dot for the decimals), null for an empty box, and NaN for
/// anything else (a sign, words, an exponent, two separators).
double? readUpTo(String typed) {
  final text = typed.trim();
  if (text.isEmpty) return null;
  if (!_plainMoney.hasMatch(text)) return double.nan;
  return double.tryParse(text.replaceFirst(',', '.')) ?? double.nan;
}

/// A number as it goes over the wire: 30, not 30.0.
num wireNumber(num n) => n is double && n.isFinite && n == n.truncateToDouble() ? n.toInt() : n;

/// A number as a money box shows it: "30", "12.5".
String plainNumber(num n) => '${wireNumber(n)}';

/// The spend limit over the gateway. 0 means every purchase asks.
class PurchasesRepo {
  const PurchasesRepo(this._api);

  final ApiClient _api;

  // Never trust the wire: anything but a number from 0 up is said, not shown.
  num _limit(Object? data) {
    final limit = data is Map ? data['limit'] : null;
    if (limit is num && limit.isFinite && limit >= 0) return limit;
    throw const ApiException(spendLimitUnread);
  }

  Future<num> limit() async => _limit(await _api.get(spendLimitPath));

  /// 422 (a plain sentence) for a number outside 0–100000.
  Future<num> setLimit(num limit) async =>
      _limit(await _api.put(spendLimitPath, {'limit': wireNumber(limit)}));
}

final purchasesRepoProvider =
    Provider<PurchasesRepo>((ref) => PurchasesRepo(ref.watch(apiClientProvider)));

/// The saved limit for a line that only shows it; invalidate after a save.
final spendLimitProvider = FutureProvider.autoDispose<num>(
    (ref) => ref.watch(purchasesRepoProvider).limit());
