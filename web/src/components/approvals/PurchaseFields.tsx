import { Field } from "../../ui/Field";
import { Input } from "../../ui/Input";
import type { PurchaseOut } from "../../api/types";
import { AMOUNT_NOT_SHOWN, PURCHASE_AMOUNT_LABEL, PURCHASE_SITE_LABEL, UP_TO_HINT, UP_TO_LABEL, UP_TO_MAX_CHARS } from "./constants";

export interface Currency {
  sign: string; // "€", "$", "USD": whatever the page wrote beside the number
  before: boolean; // written before the number ("€12") or after it ("12 €")
}

// The currency as the page wrote it: what is left of the amount once its number is taken out. Null when the amount
// wasn't read or carries no sign.
export function currencyOf(amount: string): Currency | null {
  const text = amount.trim();
  const sign = text.replace(/[\d.,'\s]/g, "");
  if (!sign || sign === text) return null;
  return { sign, before: text.startsWith(sign) };
}

// What you typed in Up to: a number (a comma or a dot for the decimals), null for an empty box, NaN for anything else.
export function readUpTo(typed: string): number | null {
  const text = typed.trim().replace(",", ".");
  if (!text) return null;
  return /^\d+(\.\d+)?$/.test(text) ? Number(text) : Number.NaN;
}

// Up to is offered only where the card's Allow can leave an allowance (never a routine's card; an older server
// sends no `carries`, which counts as yes).
export const offersUpTo = (purchase: PurchaseOut) => purchase.carries !== false;

// A Purchase card's own rows (buy on your word, owner 2026-12-10): the site, the amount as the page wrote it, and
// Up to, the most your Allow covers on that site for the rest of the run. The server checks Up to; a refusal is
// said on the card.
export function PurchaseFields({ purchase, upTo, disabled, onUpTo }: {
  purchase: PurchaseOut; upTo: string; disabled: boolean; onUpTo: (typed: string) => void;
}) {
  const currency = currencyOf(purchase.amount);
  const sign = currency
    ? <span className="purchase__currency" data-testid="purchase-currency" aria-hidden="true">{currency.sign}</span>
    : null;
  return (
    <div className="purchase">
      <dl className="purchase__facts">
        <div className="purchase__fact">
          <dt>{PURCHASE_SITE_LABEL}</dt>
          <dd>{purchase.host}</dd>
        </div>
        <div className="purchase__fact">
          <dt>{PURCHASE_AMOUNT_LABEL}</dt>
          <dd>{purchase.amount || AMOUNT_NOT_SHOWN}</dd>
        </div>
      </dl>
      {offersUpTo(purchase) ? (
        <Field label={UP_TO_LABEL} hint={UP_TO_HINT} className="purchase__up-to">
          <span className="purchase__money">
            {currency?.before ? sign : null}
            <Input controlSize="sm" value={upTo} disabled={disabled} inputMode="decimal" maxLength={UP_TO_MAX_CHARS}
              autoComplete="off" spellCheck={false} onChange={(event) => onUpTo(event.target.value)} />
            {currency && !currency.before ? sign : null}
          </span>
        </Field>
      ) : null}
    </div>
  );
}
