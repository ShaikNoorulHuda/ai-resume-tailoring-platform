import { describe, expect, it } from "vitest";

import { MAX_FILE_SIZE_BYTES, validateResumeFile } from "./resume";

function makeFile(name: string, sizeBytes: number): File {
  return new File([new Uint8Array(sizeBytes)], name);
}

describe("validateResumeFile", () => {
  it("accepts a PDF under the size limit", () => {
    expect(validateResumeFile(makeFile("resume.pdf", 1024))).toBeNull();
  });

  it("accepts a DOCX under the size limit", () => {
    expect(validateResumeFile(makeFile("resume.docx", 1024))).toBeNull();
  });

  it("accepts a TXT under the size limit", () => {
    expect(validateResumeFile(makeFile("resume.txt", 1024))).toBeNull();
  });

  it("rejects an unsupported extension", () => {
    expect(validateResumeFile(makeFile("resume.png", 1024))).not.toBeNull();
  });

  it("rejects a file over the size limit", () => {
    expect(validateResumeFile(makeFile("resume.pdf", MAX_FILE_SIZE_BYTES + 1))).not.toBeNull();
  });

  it("is case-insensitive on extension", () => {
    expect(validateResumeFile(makeFile("RESUME.PDF", 1024))).toBeNull();
  });
});
