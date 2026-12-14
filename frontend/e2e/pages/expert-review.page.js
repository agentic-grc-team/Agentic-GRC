export class ExpertReviewPage {
  constructor(page) {
    this.page = page;
  }

  async open() {
    await this.page.getByRole("button", { name: "Expert reviews" }).click();
  }

  async accept(comment = "Reviewed against the uploaded policy.") {
    await this.page.getByLabel("Review comment").fill(comment);
    await this.page.getByRole("button", { name: "Accept" }).click();
  }
}
