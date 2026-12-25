import { useEffect, useState } from "react";
import { getApproval } from "../../api/approvals";
import { describeError } from "../../api/client";
import type { ApprovalStepOut } from "../../api/types";
import { CROP_FAILED, CU_ACT_TOOLS, UPLOAD_PICTURE_ALT, UPLOAD_PICTURE_TOOL } from "./constants";

// Plain base64 only: anything else never reaches the data address.
const BASE64 = /^[A-Za-z0-9+/]+={0,2}$/;

// The button's words, from the card's title ("Click 'Buy now'" → "Buy now"); the whole title when it quotes none.
export function buttonLabel(title: string): string {
  const quoted = /'(.+)'/.exec(title);
  return quoted ? quoted[1] : title;
}

// C3: the picture of the button the bot wants to press, as the server cut it from the page.
export function CropView({ crop, label, alt, hero = false }: { crop: string; label: string; alt?: string; hero?: boolean }) {
  if (!BASE64.test(crop)) return null;
  return <img className={hero ? "crop-view crop-view--hero" : "crop-view"} src={`data:image/jpeg;base64,${crop}`} alt={alt ?? `The button: ${label}`} />;
}

// A screen act's picture, fetched once from the full card (live frames and lists never carry it). A failed fetch
// says so in one quiet line; the card still works with its words.
// "1 of 4" from an upload step's Picture row ("Picture 1 of 4 you sent in this chat"), or "".
export function picturePlace(step: ApprovalStepOut): string {
  const row = step.rows.find((r) => r.key === "picture_row");
  const m = row ? /(\d+) of (\d+)/.exec(row.value) : null;
  return m ? `${m[1]} of ${m[2]}` : "";
}

export function StepCrop({ cardId, index, step, hero = false, host }: {
  cardId: string; index: number; step: ApprovalStepOut; hero?: boolean; host?: string;
}) {
  const act = CU_ACT_TOOLS.has(step.tool);
  const [crop, setCrop] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!act) return undefined;
    let cancelled = false;
    getApproval(cardId, true)
      .then((card) => { if (!cancelled) setCrop(card.steps[index]?.crop ?? null); })
      .catch((err: unknown) => {
        if (cancelled) return;
        console.warn("approval crop", describeError(err));
        setError(CROP_FAILED);
      });
    return () => { cancelled = true; };
  }, [act, cardId, index]);
  if (error) return <p className="crop-view__failed">{error}</p>;
  const alt = step.tool === UPLOAD_PICTURE_TOOL ? UPLOAD_PICTURE_ALT : undefined;
  if (!crop) return null;
  const picture = <CropView crop={crop} label={buttonLabel(step.title)} alt={alt} hero={hero} />;
  if (!hero) return picture;
  const place = picturePlace(step);
  return (
    <div className="crop-hero">
      {picture}
      {host ? <span className="crop-hero__host">{host}</span> : null}
      {place ? <span className="crop-hero__place">{place}</span> : null}
    </div>
  );
}
