import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import LandingPage, { FEATURES, ROLES } from "./LandingPage.jsx";
import { smoothScrollToElement } from "./smoothScroll.js";

vi.mock("./smoothScroll.js", () => ({ smoothScrollToElement: vi.fn() }));

function renderLanding() {
  return render(
    <LandingPage>
      <form aria-label="Sign-in slot">
        <label>
          Email address
          <input type="email" />
        </label>
      </form>
    </LandingPage>,
  );
}

describe("LandingPage", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    window.scrollY = 0;
  });

  it("explains the product in a single page heading and renders the sign-in slot", () => {
    renderLanding();

    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(
      screen.getByRole("heading", { level: 1, name: /run as a conversation/ }),
    ).toBeInTheDocument();
    expect(screen.getByRole("form", { name: "Sign-in slot" })).toBeInTheDocument();
    const header = document.querySelector(".landing-header");
    expect(within(header).getByRole("link", { name: "Agentic GRC home" })).toBeInTheDocument();
  });

  it("closes with a footer that repeats the brand and the page sections", () => {
    renderLanding();

    const footer = screen.getByRole("contentinfo");
    expect(within(footer).getByRole("link", { name: "Agentic GRC home" })).toBeInTheDocument();
    expect(within(footer).getByText(/NIST Cybersecurity Framework 2\.0/)).toBeInTheDocument();
    const nav = within(footer).getByRole("navigation", { name: "Footer" });
    expect(
      within(nav)
        .getAllByRole("link")
        .map((link) => link.getAttribute("href")),
    ).toEqual(["#landing-how", "#landing-roles", "#landing-sign-in"]);

    fireEvent.click(within(nav).getByRole("link", { name: "Roles" }));
    expect(smoothScrollToElement).toHaveBeenLastCalledWith(
      document.getElementById("landing-roles"),
      expect.any(Object),
    );
  });

  it("shows every assessment step with a described product screenshot", () => {
    renderLanding();

    const how = screen.getByRole("region", { name: "From the first question to a signed report." });
    expect(
      within(how)
        .getAllByRole("heading", { level: 3 })
        .map((h) => h.textContent),
    ).toEqual(FEATURES.map((feature) => feature.heading));
    const screenshots = within(how).getAllByRole("img");
    expect(screenshots).toHaveLength(FEATURES.length);
    screenshots.forEach((image, index) => {
      expect(image).toHaveAccessibleName(FEATURES[index].alt);
      expect(image.getAttribute("src")).toMatch(new RegExp(`${FEATURES[index].image}$`));
    });
  });

  it("lists which workspace sections each role can open", () => {
    renderLanding();

    const roles = screen.getByRole("region", { name: /Everyone works in one place/ });
    expect(
      within(roles)
        .getAllByRole("heading", { level: 3 })
        .map((h) => h.textContent),
    ).toEqual(ROLES.map((role) => role.title));
    const representative = within(roles).getByRole("list", { name: "Representative workspace" });
    expect(within(representative).getByText("Expert reviews").closest("li")).toHaveClass(
      "is-excluded",
    );
    expect(within(representative).getByText("Interview").closest("li")).toHaveClass("is-included");
    const consultant = within(roles).getByRole("list", { name: "Consultant workspace" });
    expect(consultant.querySelectorAll(".is-excluded")).toHaveLength(0);
  });

  it("links the page navigation to existing sections", () => {
    const { container } = renderLanding();
    const nav = screen.getByRole("navigation", { name: "Landing page" });

    for (const link of within(nav).getAllByRole("link")) {
      const id = link.getAttribute("href").slice(1);
      expect(container.querySelector(`#${id}`)).not.toBeNull();
    }
  });

  it("moves focus to the sign-in form from the closing call to action", () => {
    renderLanding();

    fireEvent.click(screen.getByRole("link", { name: "Go to sign in" }));

    expect(screen.getByLabelText("Email address")).toHaveFocus();
  });

  it("glides to a section from the header, stops below the sticky header and focuses it", () => {
    const scroll = vi.mocked(smoothScrollToElement);
    scroll.mockClear();
    renderLanding();
    const header = document.querySelector(".landing-header");
    header.getBoundingClientRect = () => ({ height: 71 });
    const nav = screen.getByRole("navigation", { name: "Landing page" });

    fireEvent.click(within(nav).getByRole("link", { name: "Roles" }));

    const roles = document.getElementById("landing-roles");
    expect(scroll).toHaveBeenCalledWith(roles, { offset: 71 });
    expect(roles).toHaveFocus();
  });

  it("glides back to the sign-in form from the closing call to action", () => {
    const scroll = vi.mocked(smoothScrollToElement);
    scroll.mockClear();
    renderLanding();

    fireEvent.click(screen.getByRole("link", { name: "Go to sign in" }));

    expect(scroll).toHaveBeenCalledWith(document.getElementById("landing-sign-in"), {
      block: "center",
    });
    expect(screen.getByLabelText("Email address")).toHaveFocus();
  });

  it("still glides back to the form when its fields are disabled", () => {
    const scroll = vi.mocked(smoothScrollToElement);
    scroll.mockClear();
    render(
      <LandingPage>
        <input type="email" aria-label="Email address" disabled />
      </LandingPage>,
    );

    const link = screen.getByRole("link", { name: "Go to sign in" });
    const click = new MouseEvent("click", { bubbles: true, cancelable: true });
    link.dispatchEvent(click);

    expect(click.defaultPrevented).toBe(true);
    expect(scroll).toHaveBeenCalledWith(document.getElementById("landing-sign-in"), {
      block: "center",
    });
    expect(screen.getByLabelText("Email address")).not.toHaveFocus();
  });

  it("gives the sticky header its background only after the page scrolls", () => {
    renderLanding();
    const header = document.querySelector(".landing-header");
    expect(header).not.toHaveClass("is-scrolled");

    act(() => {
      window.scrollY = 300;
      window.dispatchEvent(new Event("scroll"));
    });
    expect(header).toHaveClass("is-scrolled");

    act(() => {
      window.scrollY = 0;
      window.dispatchEvent(new Event("scroll"));
    });
    expect(header).not.toHaveClass("is-scrolled");
  });

  it("keeps the header free of a second sign-in button", () => {
    renderLanding();
    const header = document.querySelector(".landing-header");

    expect(within(header).queryByText(/sign in/i)).not.toBeInTheDocument();
  });

  it("puts the decorative control IDs behind the hero, hidden from assistive technology", () => {
    const { container } = renderLanding();
    const hero = container.querySelector(".landing-hero");
    const texture = hero.querySelector(".landing-hero-texture");

    expect(texture).toHaveAttribute("aria-hidden", "true");
    expect(hero.firstElementChild).toBe(texture);
  });

  it("keeps the assistant illustration out of the accessibility tree", () => {
    const { container } = renderLanding();
    const avatar = container.querySelector(".landing-avatar");

    expect(avatar).toHaveAttribute("aria-hidden", "true");
    expect(avatar.querySelector("img").getAttribute("src")).toMatch(
      /avatars\/interview-robot\.webp$/,
    );
  });

  it("lets the assistant react to the sign-in field that has focus", () => {
    const { container } = render(
      <LandingPage>
        <input type="email" aria-label="Email address" />
        <input id="login-password" type="password" aria-label="Password" />
      </LandingPage>,
    );
    const avatar = container.querySelector(".landing-avatar");

    fireEvent.focus(screen.getByLabelText("Email address"));
    expect(avatar).toHaveAttribute("data-mood", "smile");
    fireEvent.blur(screen.getByLabelText("Email address"));
    fireEvent.focus(screen.getByLabelText("Password"));
    expect(avatar).toHaveAttribute("data-mood", "privacy");
    fireEvent.blur(screen.getByLabelText("Password"));
    expect(avatar).toHaveAttribute("data-mood", "idle");
  });

  it("reveals sections on scroll only when the browser supports it", () => {
    const observed = [];
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        constructor(callback) {
          this.callback = callback;
        }
        observe(target) {
          observed.push(target);
        }
        unobserve() {}
        disconnect() {}
      },
    );
    const { container, unmount } = renderLanding();
    const root = container.querySelector(".landing");

    expect(root).toHaveClass("has-reveal");
    expect(observed.filter((target) => target.hasAttribute("data-reveal")).length).toBe(
      container.querySelectorAll("[data-reveal]").length,
    );
    unmount();
    vi.unstubAllGlobals();

    const { container: plain } = renderLanding();
    expect(plain.querySelector(".landing")).not.toHaveClass("has-reveal");
  });
});
