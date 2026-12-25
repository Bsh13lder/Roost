import { fileSize, fileUrl, type FileMeta } from "../../api/files";

// A message's files: one chip each, with its name and size; a click downloads it from the gateway.
export function MessageFiles({ files }: { files: readonly FileMeta[] }) {
  if (files.length === 0) return null;
  return (
    <ul className="message-files">
      {files.map((file) => (
        <li key={file.id}>
          <a className="message-files__chip" data-kind={file.kind} href={fileUrl(file.id)} download={file.name}>
            <span aria-hidden="true">{file.kind === "other" ? "📎" : "📄"}</span>
            <span className="message-files__name">{file.name}</span>
            <span className="message-files__size">{fileSize(file.size)}</span>
          </a>
        </li>
      ))}
    </ul>
  );
}
