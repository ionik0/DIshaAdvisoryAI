// Shapes returned by the backend's uploads feature (backend: app/features/uploads/models.py).

export type DocumentKind = "pdf" | "docx" | "txt" | "csv" | "jpg" | "png";

// reading: the knowledge base is reading it. loaded: stored for this business only.
// needs_changes: nothing stored, some lines look like instructions to the AI.
// failed: could not be read; remove it and try again.
export type DocumentStatus = "reading" | "loaded" | "needs_changes" | "failed";

export type UploadedDocument = {
  document_id: string;
  file_name: string;
  kind: DocumentKind;
  size_bytes: number;
  status: DocumentStatus;
  passages: number | null;
  flagged_lines: string[];
  message: string | null; // why a failed file could not be read, as the knowledge base wrote it
  created_at: string;
};

export type DocumentsReply = {
  can_upload: boolean;
  max_files: number;
  documents: UploadedDocument[];
};
