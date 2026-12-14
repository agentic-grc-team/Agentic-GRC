export class ReportPage {
  constructor(page) {
    this.page = page;
  }

  async open() {
    await this.page.getByRole("button", { name: "Reports" }).click();
  }

  async downloadPdf() {
    await this.page.getByRole("button", { name: "Download PDF" }).click();
  }
}
