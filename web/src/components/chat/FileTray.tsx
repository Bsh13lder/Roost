import type { FileTray as Tray } from "./useFileTray";

// The files waiting above the composer, each "name · size" with its ×; a failure says why and Send again retries.
export function FileTray({ tray }: { tray: Tray }) {
  const { items, busy, error } = tray;
  if (items.length === 0 && !error) return null;
  return (
    <div className="file-tray">
      {items.length > 0 ? (
        <ul className="file-tray__list">
          {items.map((item) => (
            <li key={item.key} className="file-tray__item">
              <span className="file-tray__label">{item.label}</span>
              {busy ? null : (
                <button type="button" className="file-tray__remove" onClick={() => tray.remove(item.key)}
                  aria-label={`Remove ${item.file.name}`}>×</button>
              )}
            </li>
          ))}
        </ul>
      ) : null}
      {busy ? <p className="file-tray__note" role="status">Sending files…</p> : null}
      {error ? <p className="file-tray__error" role="alert">{error}</p> : null}
    </div>
  );
}
