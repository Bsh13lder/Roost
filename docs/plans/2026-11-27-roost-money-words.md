# Money words, message times and the Give it back note (owner, 2026-11-27)

Status: built 2026-11-27. As built (after two security reviews): the soft paying words stay `spend` always, as
before (credits never lift them: "Place your order (earn 5 coins)" would otherwise charge a saved card), so M1 holds
only for send, submit and accept words; a currency amount is read from the button's own label or its dialog, never a
whole form (a "$25.00/hr" rate box must not price "Submit proposal"); every amount is kept (the largest, the dialog's
first and last); Enter follows the browser's first submit button, skipping toggles. The sections below are the plan.

## Owner decisions

- **M1** Upwork Connects (and any site's own credits) are not a payment: "it's sending a job request, not payment".
  A proposal that costs Connects is a `send` that shows its cost. "Buy Connects" stays `spend` and always asks.
- **M2** (owner, 2026-11-27: "it's AI; if it counts it needs to ask, it asks") A send, submit or accept click with a
  real currency amount on the button or in its form or dialog ("Hire for $400", "Send offer · $400", "Confirm ·
  Total €36") is not a fixed rule: it goes to the reviewer on the bot's own model with the amount as a fact, which
  runs it only when your words clearly cover that amount and otherwise asks. Card boxes (a card form or a payment
  frame) and the core paying words (pay, buy, checkout, send money…) always ask, with no model. A plain "Accept" of
  terms with no amount still runs in the owner's chat.
- Payments always ask (standing rule).

## 1. The language engine (`roost/computer_use/commit_words.py`)

Fable's review is the design: why a proposal asked as a payment, the lexicon audit and the rules below.

- New signal `PageTarget.money`: `"card"` (a card box in the form, or a cross-origin frame from a payment host),
  `"currency"` (a currency amount on the label or in its form's/dialog's text), `"credits"` (a count with a credit
  noun: Connects, credits, coins, tokens, créditos; no currency), else `""`.
- `SPEND_CORE` (pay, buy, purchase, checkout, place order, donate, top up, add funds, pagar, comprar…) is always
  spend. `SPEND_WITH_MONEY` (bid, place bid, boost, credits, renew, upgrade, subscribe, order alone, pujar, puja,
  mejorar, renovar, suscribirse, compra, pedido, pago…) is spend only with card or currency money; otherwise the rest
  of the label decides, and a soft word alone is `submit` (never browsing).
- Any commit word with `money` card or currency is spend (M2; closes "Send money" and a checkout whose card boxes
  are in a Stripe iframe).
- A checkbox, radio, `<label>` or option is browsing unless a `SPEND_CORE` word is on it.
- Enter is classed by an explicit `type=submit` control, else the form's last typeless button.
- A credits count on a stored act may only stay or fall (a card made at 12 Connects is refused at 62), and more than
  `CREDITS_PER_ACT_MAX` credits asks.
- A credits cost shows as a "Costs 12 Connects" row on the Send and Ask cards and is a field for the reviewers.
- The Pay card is shown only for `money == "card"`; any other spend is a plain Ask card.

## 2. Message times

Every message shows its time: on the web always under the message, not only on hover; on the phone Reports and
cards too.

## 3. The Give it back note

Give it back (plain control and the Stuck card's clear) gets an optional `note` ("What should the bot know?", up to
`GIVE_BACK_NOTE_MAX_CHARS` = 4000), posted as the owner's own words with the continue line and never saved in Vault.
"Which account did you use?" stays a short label.
