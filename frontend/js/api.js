// Talks to the TravelPoll REST API on the same server. The session JWT is kept in localStorage
// and sent as "Authorization: Bearer <token>" on every request.

const TOKEN_KEY = "travelpoll.token";
const USER_KEY = "travelpoll.user";

export class ApiError extends Error {
  constructor(status, body) {
    super(body?.errorMessage || `Request failed (${status})`);
    this.status = status;
    this.code = body?.errorCode;
    this.details = body?.details;
  }
}

export const session = {
  get token() {
    return localStorage.getItem(TOKEN_KEY);
  },
  get user() {
    try {
      return JSON.parse(localStorage.getItem(USER_KEY));
    } catch {
      return null;
    }
  },
  save(token, user) {
    localStorage.setItem(TOKEN_KEY, token);
    localStorage.setItem(USER_KEY, JSON.stringify(user));
  },
  clear() {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
  },
};

// Called when the server says the session is no longer valid.
let onSignedOut = () => {};
export function whenSignedOut(callback) {
  onSignedOut = callback;
}

/** Sends a request and returns the parsed response envelope ({ data, total_count, ... }). */
export async function request(method, path, body) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (session.token) headers.Authorization = `Bearer ${session.token}`;
  const res = await fetch(`/api${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  if (res.status === 204) return null;
  const json = await res.json().catch(() => null);
  if (!res.ok) {
    const error = new ApiError(res.status, json);
    if (res.status === 401 && path !== "/sessions") {
      session.clear();
      onSignedOut();
    }
    throw error;
  }
  return json;
}

export const api = {
  get: (path) => request("GET", path),
  post: (path, body = {}) => request("POST", path, body),
  patch: (path, body) => request("PATCH", path, body),
  del: (path) => request("DELETE", path),
};

/** Builds a query string from an object, skipping empty values. */
export function query(params) {
  const pairs = Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== "");
  return pairs.length ? "?" + new URLSearchParams(pairs).toString() : "";
}
