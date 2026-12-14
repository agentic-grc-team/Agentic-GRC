// Evidence is uploaded and attached to controls from the "Evidence for this assessment" section of
// the Assessments screen.
export class EvidencePage {
  constructor(page) {
    this.page = page;
    this.section = page.getByRole("region", { name: "Evidence for this assessment" });
  }

  async open() {
    await this.page.getByRole("button", { name: "Assessments" }).click();
    await this.section.waitFor();
  }

  async uploadTextFile(name, contents) {
    await this.uploadFile(name, contents, "text/plain");
  }

  async uploadFile(name, contents, mimeType = "application/octet-stream") {
    await this.section.locator('input[type="file"]').setInputFiles({
      name,
      mimeType,
      buffer: Buffer.from(contents),
    });
  }

  async attachTo(controlCode, documentName) {
    await this.section
      .getByLabel(`Attach a document to ${controlCode}`)
      .selectOption({ label: documentName });
    await this.section.getByRole("button", { name: `Attach to ${controlCode}` }).click();
  }
}
