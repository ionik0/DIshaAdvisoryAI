import { apiGet, apiPost } from "@/shared/lib/api";

import type { DocumentKind, DocumentsReply, UploadedDocument } from "./types";

function documentsPath(businessId: string): string {
  return `/api/businesses/${encodeURIComponent(businessId)}/documents`;
}

export function getDocuments(businessId: string): Promise<DocumentsReply> {
  return apiGet<DocumentsReply>(documentsPath(businessId));
}

/** `content` is the whole file in standard base64. The reply comes at once, status "reading". */
export function uploadDocument(
  businessId: string,
  fileName: string,
  kind: DocumentKind,
  content: string,
): Promise<UploadedDocument> {
  return apiPost<UploadedDocument>(documentsPath(businessId),
    { file_name: fileName, kind, content });
}

export function removeDocument(businessId: string, documentId: string): Promise<void> {
  return apiPost<void>(
    `${documentsPath(businessId)}/${encodeURIComponent(documentId)}/delete`, {},
  );
}
