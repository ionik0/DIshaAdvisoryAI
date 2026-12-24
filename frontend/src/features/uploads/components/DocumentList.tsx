"use client";

// The founder's own files for one business (paid plans). The knowledge base reads each file,
// removes personal details and keeps its passages for this business only; the board and quick
// questions can then use them. The file itself is not kept. Reading takes up to about 2 minutes,
// so while a file is "reading" the list asks the backend again every few seconds.

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { dateTime } from "@/shared/lib/format";
import { errorText } from "@/shared/lib/api";
import { useLoad } from "@/shared/lib/useLoad";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";
import { ErrorLine, Loading, Muted } from "@/shared/ui/Status";

import { getDocuments, removeDocument, uploadDocument } from "../api";
import type { DocumentKind, DocumentStatus, UploadedDocument } from "../types";

const MAX_FILE_BYTES = 10 * 1024 * 1024; // the backend and the knowledge base refuse larger files
const CHECK_EVERY_MS = 5000;

// The kind the backend expects for each file name ending.
const KIND_BY_ENDING: Record<string, DocumentKind> = {
  pdf: "pdf",
  docx: "docx",
  txt: "txt",
  csv: "csv",
  jpg: "jpg",
  jpeg: "jpg",
  png: "png",
};
const ACCEPT = ".pdf,.docx,.txt,.csv,.jpg,.jpeg,.png";

const STATUS_TEXT: Record<DocumentStatus, string> = {
  reading: "Reading...",
  loaded: "Ready",
  needs_changes: "Needs changes",
  failed: "Could not be read",
};

function kindOf(fileName: string): DocumentKind | null {
  const ending = fileName.split(".").pop()?.toLowerCase() ?? "";
  return KIND_BY_ENDING[ending] ?? null;
}

function sizeText(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** The file as standard base64, without the "data:...;base64," prefix. */
function readAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const url = String(reader.result);
      resolve(url.slice(url.indexOf(",") + 1));
    };
    reader.onerror = () => reject(new Error("read failed"));
    reader.readAsDataURL(file);
  });
}

export function DocumentList({ businessId }: { businessId: string }) {
  const { data, error, loading, reload } = useLoad(
    `documents:${businessId}`, () => getDocuments(businessId),
  );
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const anyReading = data?.documents.some((doc) => doc.status === "reading") ?? false;
  useEffect(() => {
    if (!anyReading) return;
    const timer = setInterval(reload, CHECK_EVERY_MS);
    return () => clearInterval(timer);
  }, [anyReading, reload]);

  async function upload(file: File) {
    setActionError(null);
    const kind = kindOf(file.name);
    if (kind === null) {
      setActionError("Choose a PDF, DOCX, TXT, CSV, JPG or PNG file.");
      return;
    }
    if (file.size > MAX_FILE_BYTES) {
      setActionError("The file is larger than 10 MB.");
      return;
    }
    if (file.size === 0) {
      setActionError("The file is empty.");
      return;
    }
    setBusy(true);
    try {
      const content = await readAsBase64(file);
      await uploadDocument(businessId, file.name, kind, content);
      reload();
    } catch (err) {
      setActionError(errorText(err));
    } finally {
      setBusy(false);
      if (fileInput.current) fileInput.current.value = ""; // the same file can be chosen again
    }
  }

  async function remove(doc: UploadedDocument) {
    if (!window.confirm(`Remove "${doc.file_name}" for good? The board will stop using it.`)) {
      return;
    }
    setActionError(null);
    setBusy(true);
    try {
      await removeDocument(businessId, doc.document_id);
      reload();
    } catch (err) {
      setActionError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h2>Your files</h2>
      <Muted>
        Files about this business (PDF, DOCX, TXT, CSV, JPG or PNG, up to 10 MB and 25 pages).
        Personal details are removed, only this business uses them, and the file itself is not
        kept.
      </Muted>
      {loading && !data && <Loading />}
      {error && <ErrorLine text={error} />}
      {actionError && <ErrorLine text={actionError} />}
      {data && !data.can_upload && (
        <p className="mt-3 text-sm">
          Uploading your own files is part of the paid plans.{" "}
          <Link href="/plans" className="underline">See plans</Link>
        </p>
      )}
      {data && data.can_upload && (
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <input ref={fileInput} type="file" accept={ACCEPT} className="hidden"
            id={`upload-${businessId}`} disabled={busy}
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) void upload(file);
            }} />
          <Button type="button" size="sm" disabled={busy}
            onClick={() => fileInput.current?.click()}>
            Upload a file
          </Button>
          <span className="text-sm text-muted-foreground">
            Up to {data.max_files} files, 10 a day.
          </span>
        </div>
      )}
      {busy && <Loading text="Please wait..." />}
      {data && data.documents.length === 0 && data.can_upload && (
        <Muted>No files yet.</Muted>
      )}
      {data && data.documents.length > 0 && (
        <ul className="mt-3 list-none border-t pl-0!">
          {data.documents.map((doc) => (
            <li key={doc.document_id} className="mt-0! border-b py-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <span className="text-sm">
                  {/* Plain text: React escapes the file name, so nothing in it can run. */}
                  <strong className="font-medium">{doc.file_name}</strong>{" "}
                  <span className="text-muted-foreground">
                    {sizeText(doc.size_bytes)}, {dateTime(doc.created_at)}
                  </span>
                </span>
                <span className="flex items-center gap-2">
                  <Badge variant={doc.status === "loaded" ? "secondary" : "outline"}>
                    {STATUS_TEXT[doc.status]}
                  </Badge>
                  {doc.status !== "reading" && (
                    <Button type="button" size="sm" variant="outline" disabled={busy}
                      onClick={() => void remove(doc)}>
                      Remove
                    </Button>
                  )}
                </span>
              </div>
              {doc.status === "needs_changes" && (
                <div className="mt-2 text-sm">
                  <p>
                    Nothing was stored. These lines look like instructions to the AI. Remove them,
                    then remove this file and upload it again:
                  </p>
                  <ul className="mt-1">
                    {doc.flagged_lines.map((line, index) => (
                      <li key={index} className="text-muted-foreground">{line}</li>
                    ))}
                  </ul>
                </div>
              )}
              {doc.status === "failed" && (
                <div className="mt-2 text-sm">
                  {/* Plain text: React escapes the knowledge base's message. */}
                  <p>{doc.message ?? "This file could not be read."}</p>
                  <Muted>Remove this file, then upload it again.</Muted>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
