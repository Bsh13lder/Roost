// The small line icons of the Ask cards (decorative: the words beside them say it all).
const base = { width: 18, height: 18, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinecap: "round", strokeLinejoin: "round", "aria-hidden": true, focusable: false } as const;

export const CheckIcon = () => <svg {...base} className="ask-icon ask-icon--small ask-icon--ok"><path d="M5 12l5 5 9-10" /></svg>;
export const CrossIcon = () => <svg {...base} className="ask-icon ask-icon--small"><path d="M6 6l12 12M18 6L6 18" /></svg>;
export const AlertIcon = () => (
  <svg {...base} className="ask-icon ask-icon--small ask-icon--alert"><circle cx="12" cy="12" r="9" /><path d="M12 7v6M12 16.5v.5" /></svg>
);
export const SendIcon = () => <svg {...base}><path d="M4 12l16-8-6 16-2-6-8-2z" /></svg>;
export const QuestionIcon = () => <svg {...base}><circle cx="12" cy="12" r="9" /><path d="M9.5 9.5a2.5 2.5 0 015 .5c0 1.5-2.5 2-2.5 3.5M12 17v.5" /></svg>;
export const UploadIcon = () => <svg {...base}><path d="M12 16V5M7 10l5-5 5 5M5 19h14" /></svg>;
