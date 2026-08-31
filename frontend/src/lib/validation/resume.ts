export const MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024;
export const ACCEPTED_EXTENSIONS = [".pdf", ".docx", ".txt"];

/**
 * Client-side pre-check only, purely for fast UI feedback — the server
 * re-validates the actual file content regardless (magic-byte sniffing,
 * see backend/app/core/file_validation.py) and never trusts this.
 */
export function validateResumeFile(file: File): string | null {
  const hasAcceptedExtension = ACCEPTED_EXTENSIONS.some((ext) => file.name.toLowerCase().endsWith(ext));
  if (!hasAcceptedExtension) {
    return "Only PDF, DOCX, and TXT files are accepted.";
  }
  if (file.size > MAX_FILE_SIZE_BYTES) {
    return "File exceeds the 5MB size limit.";
  }
  return null;
}
