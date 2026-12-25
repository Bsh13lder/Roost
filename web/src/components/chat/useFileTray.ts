import { useCallback, useRef, useState } from "react";
import { FILES_MAX, fileSize, uploadFile, type FileMeta } from "../../api/files";
import { describeError } from "../../api/client";

export const TOO_MANY_FILES = `Up to ${FILES_MAX} files at a time.`;

// One file waiting above the composer; `uploaded` once the server took it, so a retry skips it.
export interface FileItem {
  readonly key: number;
  readonly file: File;
  readonly label: string; // "contract.pdf · 2.1 MB"
  readonly uploaded?: FileMeta;
}

export interface FileTray {
  readonly items: readonly FileItem[];
  readonly busy: boolean;
  readonly error: string | null;
  add: (files: readonly File[]) => void;
  remove: (key: number) => void;
  upload: (threadId: string) => Promise<FileMeta[] | null>;
  clear: () => void;
}

export function useFileTray(): FileTray {
  const [items, setItems] = useState<readonly FileItem[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const nextKey = useRef(0);
  const current = useRef(items);
  current.current = items;

  const add = useCallback((files: readonly File[]) => {
    const now = current.current;
    if (now.length + files.length > FILES_MAX) { setError(TOO_MANY_FILES); return; }
    setError(null);
    setItems([...now, ...files.map((file) => ({
      key: nextKey.current++, file, label: `${file.name} · ${fileSize(file.size)}`,
    }))]);
  }, []);

  const remove = useCallback((key: number) => {
    setError(null);
    setItems(current.current.filter((item) => item.key !== key));
  }, []);

  // Every file not yet taken, in order; null (with the reason in `error`) when one fails.
  const upload = useCallback(async (threadId: string): Promise<FileMeta[] | null> => {
    setBusy(true);
    setError(null);
    let list = current.current;
    const taken: FileMeta[] = [];
    try {
      for (const item of list) {
        const meta = item.uploaded ?? await uploadFile(threadId, item.file);
        taken.push(meta);
        list = list.map((each) => (each.key === item.key ? { ...each, uploaded: meta } : each));
        setItems(list);
      }
      return taken;
    } catch (err) {
      setError(describeError(err));
      return null;
    } finally {
      setBusy(false);
    }
  }, []);

  const clear = useCallback(() => { setItems([]); setError(null); }, []);

  return { items, busy, error, add, remove, upload, clear };
}
