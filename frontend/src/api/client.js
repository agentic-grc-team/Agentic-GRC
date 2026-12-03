import { DEFAULT_API_BASE_URL } from "../basePath.js";

const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL || DEFAULT_API_BASE_URL).replace(/\/$/, "");

export class ApiError extends Error {
  constructor(status, body) {
    const detailMessage = typeof body?.detail === "string" ? body.detail : body?.detail?.message;
    const fallback = [502, 503, 504].includes(status)
      ? "The server is temporarily unavailable. Please try again."
      : `Request failed (${status}).`;
    super(typeof detailMessage === "string" && detailMessage.trim() ? detailMessage : fallback);
    this.name = "ApiError";
    this.status = status;
    this.body = body;
  }
}

let accessTokenRefresher = null;

// The auth layer registers how to obtain a renewed access token. Supabase only refreshes the
// token on a timer while the tab is visible, so a request can still carry a token that expired
// while the tab was in the background; on a 401 the request is retried once with a renewed token.
export function setAccessTokenRefresher(refresher) {
  accessTokenRefresher = refresher;
  return () => {
    if (accessTokenRefresher === refresher) {
      accessTokenRefresher = null;
    }
  };
}

// Requests fired together after the tab wakes up all get a 401 for the same stale token. They
// share one renewal, so one rejected refresh cannot sign the user out while another succeeds.
let renewalInFlight = null;

function renewedAccessToken(staleToken) {
  if (!accessTokenRefresher) {
    return Promise.resolve(null);
  }
  if (renewalInFlight?.staleToken === staleToken) {
    return renewalInFlight.promise;
  }
  const refresher = accessTokenRefresher;
  const promise = (async () => {
    try {
      const token = await refresher(staleToken);
      return token && token !== staleToken ? token : null;
    } catch {
      return null;
    }
  })();
  const renewal = { staleToken, promise };
  renewalInFlight = renewal;
  void promise.finally(() => {
    if (renewalInFlight === renewal) {
      renewalInFlight = null;
    }
  });
  return promise;
}

// Runs send(token) and, if it fails with a 401, retries it once with a renewed token. Use it for
// any authenticated request that does not go through apiRequest, such as file downloads.
export async function withAccessTokenRetry(accessToken, send) {
  try {
    return await send(accessToken);
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 401 || !accessToken) {
      throw error;
    }
    const renewed = await renewedAccessToken(accessToken);
    if (!renewed) {
      throw error;
    }
    return send(renewed);
  }
}

export function apiUrl(path) {
  return `${apiBaseUrl}${path.startsWith("/") ? path : `/${path}`}`;
}

export function apiRequest(path, { accessToken, ...options } = {}) {
  return withAccessTokenRetry(accessToken, (token) => sendRequest(path, token, options));
}

async function sendRequest(path, accessToken, options) {
  const headers = new Headers(options.headers || {});
  headers.set("Accept", "application/json");

  if (options.body instanceof FormData) {
    // The browser supplies the multipart boundary.
    headers.delete("Content-Type");
  } else if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }

  let response;
  try {
    response = await fetch(apiUrl(path), {
      ...options,
      headers,
      credentials: "omit",
    });
  } catch {
    throw new Error("Could not connect to the server. Check your connection and try again.");
  }

  if (response.status === 204) {
    return null;
  }

  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new ApiError(response.status, body);
  }
  return body;
}

export async function checkApiHealth(options = {}) {
  return apiRequest("/health", options);
}
