import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../purchases/purchases_repo.dart';
import '../../theme/tokens.dart';
import 'approval_cards.dart';
import 'ask_card.dart';
import 'card_base.dart';

export '../../purchases/purchases_repo.dart' show plainNumber, readUpTo;

/// The Purchase card (buy on your word, owner 2026-12-10, roost/purchases/): Allow · Don't allow, and Up to.
const purchaseCardName = 'Purchase card';
const purchaseSiteLabel = 'Site';
const purchaseAmountLabel = 'Amount';
const amountNotShown = 'Amount not shown';
const upToLabel = 'Up to';
const upToHint = 'The most it may spend on this site for the rest of this task.';
const upToNotANumber = 'Type a number for Up to, like 30.';

/// A card's `purchase` block (`{host, amount, up_to}`), or null when it is not a Purchase card.
Json? purchaseOf(Json card) {
  final p = card['purchase'];
  return p is Map ? p.cast<String, dynamic>() : null;
}

/// The currency as the page wrote it: what is left of the amount once its number is taken out, and whether it
/// stood before the number ("€12") or after it ("12 €"). Null when the amount wasn't read or carries no sign.
({String sign, bool before})? currencyOf(String amount) {
  final text = amount.trim();
  final sign = text.replaceAll(RegExp(r"[\d.,'\s]"), '');
  if (sign.isEmpty || sign == text) return null;
  return (sign: sign, before: text.startsWith(sign));
}

/// Up to is offered only where the card's Allow can leave an allowance (never a routine's card; an older server
/// sends no `carries`, which counts as yes).
bool offersUpTo(Json purchase) => purchase['carries'] != false;

String _startingUpTo(Json purchase) {
  final upTo = purchase['up_to'];
  return upTo is num && upTo.isFinite ? plainNumber(upTo) : '';
}

/// The Ask card with a Purchase card's own rows. Allow carries Up to, the most your Allow covers on that site
/// for the rest of the run; an empty box leaves it to the server (the amount read). The server checks Up to, and
/// its refusal is said on the card, which stays open with what you typed.
class PurchaseAskCard extends StatefulWidget {
  const PurchaseAskCard(
      {super.key, required this.ctx, required this.card, required this.purchase});
  final CardCtx<Json> ctx;
  final Json card;
  final Json purchase;

  @override
  State<PurchaseAskCard> createState() => _PurchaseAskState();
}

class _PurchaseAskState extends State<PurchaseAskCard> {
  late final _upTo = TextEditingController(text: _startingUpTo(widget.purchase));
  String? _problem;

  @override
  void dispose() {
    _upTo.dispose();
    super.dispose();
  }

  void _allow() {
    final most = offersUpTo(widget.purchase) ? readUpTo(_upTo.text) : null;
    if (most != null && most.isNaN) {
      setState(() => _problem = upToNotANumber);
      return;
    }
    setState(() => _problem = null);
    final id = str(widget.card['id']);
    widget.ctx.act((api) => answerApproval(
        api, id, 'yes', most == null ? const {} : {'up_to': wireNumber(most)}));
  }

  @override
  Widget build(BuildContext context) => buildAskCard(
        widget.ctx,
        widget.card,
        label: purchaseCardName,
        onAllow: _allow,
        extra: PurchaseFields(
          purchase: widget.purchase,
          upTo: _upTo,
          enabled: !widget.ctx.busy,
          problem: _problem,
        ),
      );
}

/// A Purchase card's rows: the site, the amount as the page wrote it, and the Up to box.
class PurchaseFields extends StatelessWidget {
  const PurchaseFields(
      {super.key,
      required this.purchase,
      required this.upTo,
      required this.enabled,
      this.problem});
  final Json purchase;
  final TextEditingController upTo;
  final bool enabled;
  final String? problem;

  Widget _sign(String sign) => Padding(
        padding: const EdgeInsets.symmetric(horizontal: Tokens.space2),
        child: ExcludeSemantics(
            child: Text(sign,
                key: const Key('purchase-currency'),
                style: const TextStyle(
                    color: Tokens.textSecondary, fontSize: Tokens.fsLead))),
      );

  @override
  Widget build(BuildContext context) {
    final amount = str(purchase['amount']);
    final currency = currencyOf(amount);
    return Padding(
      padding: const EdgeInsets.fromLTRB(Tokens.space2, 0, Tokens.space2, 0),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        _Fact(purchaseSiteLabel, str(purchase['host'])),
        _Fact(purchaseAmountLabel, amount.isEmpty ? amountNotShown : amount),
        if (offersUpTo(purchase)) ...[
          const SizedBox(height: Tokens.space2),
          Row(crossAxisAlignment: CrossAxisAlignment.center, children: [
            if (currency != null && currency.before) _sign(currency.sign),
            Expanded(
              child: TextField(
                key: const Key('purchase-up-to'),
                controller: upTo,
                enabled: enabled,
                autocorrect: false,
                enableSuggestions: false,
                keyboardType:
                    const TextInputType.numberWithOptions(decimal: true),
                inputFormatters: [
                  LengthLimitingTextInputFormatter(moneyBoxMaxChars)
                ],
                decoration: const InputDecoration(
                    labelText: upToLabel, helperText: upToHint, helperMaxLines: 2, isDense: true),
              ),
            ),
            if (currency != null && !currency.before) _sign(currency.sign),
          ]),
        ],
        if (problem != null) CardError(problem!),
      ]),
    );
  }
}

class _Fact extends StatelessWidget {
  const _Fact(this.label, this.value);
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(top: Tokens.space1),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          SizedBox(
            width: Tokens.space8 * 2,
            child: Text(label,
                style: const TextStyle(
                    color: Tokens.textSecondary, fontSize: Tokens.fsLabel)),
          ),
          Expanded(
              child: Text(value, style: const TextStyle(fontSize: Tokens.fsBody))),
        ]),
      );
}
