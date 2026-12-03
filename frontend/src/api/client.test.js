import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiRequest, setAccessTokenRefresher } from "./client.js";

function reply(status, body = {}) {
  return { status, ok: status >= 200 && status < 300, json: async () => body };
}

describe("apiRequest", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it.each([502, 503, 504])("uses a readable fallback for HTTP %s", async (status) => {
    fetch.mockResolvedValueOnce(reply(status));
    await expect(apiRequest("/organizations")).rejects.toMatchObject({
      status,
      message: "The server is temporarily unavailable. Please try again.",
      body: {},
    });
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("preserves a specific server error and does not replay a failed write", async () => {
    fetch.mockResolvedValueOnce(reply(503, { detail: "Email delivery is unavailable." }));
    await expect(apiRequest("/organizations", { method: "POST" })).rejects.toMatchObject({
      status: 503,
      message: "Email delivery is unavailable.",
      body: { detail: "Email delivery is unavailable." },
    });
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("describes a network failure without assuming a local backend", async () => {
    fetch.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    await expect(apiRequest("/organizations")).rejects.toThrow(
      "Could not connect to the server. Check your connection and try again.",
    );
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("sends the access token without including browser credentials", async () => {
    fetch.mockResolvedValueOnce({
      status: 200,
      ok: true,
      json: async () => ({ id: "org-1" }),
    });

    await expect(apiRequest("/organizations", { accessToken: "signed-token" })).resolves.toEqual({
      id: "org-1",
    });
    expect(fetch).toHaveBeenCalledWith(
      "/api/v1/organizations",
      expect.objectContaining({
        credentials: "omit",
        headers: expect.any(Headers),
      }),
    );
    const [, options] = fetch.mock.calls[0];
    expect(options.headers.get("Authorization")).toBe("Bearer signed-token");
  });

  it("preserves API error details for duplicate-name confirmation", async () => {
    fetch.mockResolvedValueOnce({
      status: 409,
      ok: false,
      json: async () => ({ detail: { code: "duplicate_name_requires_confirmation", matches: [] } }),
    });

    const error = await apiRequest("/organizations").catch((caught) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 409,
      body: { detail: { code: "duplicate_name_requires_confirmation" } },
    });
  });

  it("lets the browser set the multipart boundary and preserves authentication", async () => {
    fetch.mockResolvedValueOnce({ status: 200, ok: true, json: async () => ({}) });
    const body = new FormData();
    body.append("organization_id", "alpha");
    body.append("file", new File(["evidence"], "policy.txt"));
    await apiRequest("/evidence/", {
      method: "POST",
      accessToken: "signed-token",
      body,
      headers: { "Content-Type": "application/json" },
    });
    const [, options] = fetch.mock.calls[0];
    expect(options.body).toBe(body);
    expect(options.headers.has("Content-Type")).toBe(false);
    expect(options.headers.get("Authorization")).toBe("Bearer signed-token");
    expect(options.credentials).toBe("omit");
  });

  describe("after a 401", () => {
    let unregister = () => {};
    afterEach(() => unregister());

    it("retries once with a renewed token and the same request", async () => {
      const refresher = vi.fn().mockResolvedValue("fresh-token");
      unregister = setAccessTokenRefresher(refresher);
      fetch
        .mockResolvedValueOnce(reply(401, { detail: "A valid Supabase session is required." }))
        .mockResolvedValueOnce(reply(201, { id: "turn-2" }));

      const body = JSON.stringify({ content: "We use MFA.", client_request_id: "request-1" });
      await expect(
        apiRequest("/turns", { method: "POST", accessToken: "stale-token", body }),
      ).resolves.toEqual({ id: "turn-2" });

      expect(refresher).toHaveBeenCalledWith("stale-token");
      expect(fetch).toHaveBeenCalledTimes(2);
      const [, retry] = fetch.mock.calls[1];
      expect(retry.headers.get("Authorization")).toBe("Bearer fresh-token");
      expect(retry.method).toBe("POST");
      expect(retry.body).toBe(body);
    });

    it("returns the 401 when the session cannot be renewed", async () => {
      unregister = setAccessTokenRefresher(vi.fn().mockResolvedValue(null));
      fetch.mockResolvedValueOnce(reply(401, { detail: "A valid Supabase session is required." }));

      const request = apiRequest("/organizations", { accessToken: "stale-token" });
      await expect(request).rejects.toMatchObject({ status: 401 });
      expect(fetch).toHaveBeenCalledTimes(1);
    });

    it("does not retry when the refresher returns the same token or fails", async () => {
      unregister = setAccessTokenRefresher(vi.fn().mockResolvedValue("stale-token"));
      fetch.mockResolvedValueOnce(reply(401));
      await expect(
        apiRequest("/organizations", { accessToken: "stale-token" }),
      ).rejects.toBeInstanceOf(ApiError);

      unregister = setAccessTokenRefresher(vi.fn().mockRejectedValue(new Error("offline")));
      fetch.mockResolvedValueOnce(reply(401));
      await expect(
        apiRequest("/organizations", { accessToken: "stale-token" }),
      ).rejects.toMatchObject({ status: 401 });
      expect(fetch).toHaveBeenCalledTimes(2);
    });

    it("shares one renewal between requests that fail together with the same token", async () => {
      let finishRenewal;
      const refresher = vi.fn(
        () =>
          new Promise((resolve) => {
            finishRenewal = resolve;
          }),
      );
      unregister = setAccessTokenRefresher(refresher);
      fetch
        .mockResolvedValueOnce(reply(401))
        .mockResolvedValueOnce(reply(401))
        .mockResolvedValueOnce(reply(401))
        .mockResolvedValue(reply(200, { ok: true }));

      const requests = ["/a", "/b", "/c"].map((path) =>
        apiRequest(path, { accessToken: "stale-token" }),
      );
      await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(3));
      await vi.waitFor(() => expect(refresher).toHaveBeenCalled());
      finishRenewal("fresh-token");

      await expect(Promise.all(requests)).resolves.toEqual([
        { ok: true },
        { ok: true },
        { ok: true },
      ]);
      expect(refresher).toHaveBeenCalledTimes(1);
      for (const [, options] of fetch.mock.calls.slice(3)) {
        expect(options.headers.get("Authorization")).toBe("Bearer fresh-token");
      }
    });

    it("starts a new renewal once the previous one has finished", async () => {
      const refresher = vi
        .fn()
        .mockResolvedValueOnce("fresh-token")
        .mockResolvedValueOnce("fresher-token");
      unregister = setAccessTokenRefresher(refresher);
      fetch
        .mockResolvedValueOnce(reply(401))
        .mockResolvedValueOnce(reply(200))
        .mockResolvedValueOnce(reply(401))
        .mockResolvedValueOnce(reply(200));

      await apiRequest("/a", { accessToken: "stale-token" });
      await apiRequest("/b", { accessToken: "stale-token" });

      expect(refresher).toHaveBeenCalledTimes(2);
      expect(fetch.mock.calls[3][1].headers.get("Authorization")).toBe("Bearer fresher-token");
    });

    it("leaves other errors and unauthenticated requests alone", async () => {
      const refresher = vi.fn().mockResolvedValue("fresh-token");
      unregister = setAccessTokenRefresher(refresher);
      fetch.mockResolvedValueOnce(reply(403)).mockResolvedValueOnce(reply(401));

      await expect(apiRequest("/organizations", { accessToken: "token" })).rejects.toMatchObject({
        status: 403,
      });
      await expect(apiRequest("/auth/invitations/accept")).rejects.toMatchObject({ status: 401 });
      expect(refresher).not.toHaveBeenCalled();
      expect(fetch).toHaveBeenCalledTimes(2);
    });
  });
});
