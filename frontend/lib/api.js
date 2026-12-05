/** Calls to the KisanMitra backend. */
import { getAccessToken } from "@/lib/auth";

export const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export class ApiError extends Error {
  /** @param {number} status @param {string} message */
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

async function check(res) {
  if (res.ok) return res;
  let detail = res.statusText;
  try {
    detail = (await res.json()).detail || detail;
  } catch {}
  throw new ApiError(res.status, typeof detail === "string" ? detail : JSON.stringify(detail));
}

/** fetch() with the login token added when the user is logged in. */
async function apiFetch(path, init = {}) {
  const token = await getAccessToken();
  const headers = new Headers(init.headers || {});
  if (token) headers.set("Authorization", `Bearer ${token}`);
  return fetch(`${API_URL}${path}`, { ...init, headers });
}

/** @param {string} path @param {RequestInit} [init] */
async function json(path, init) {
  const res = await check(await apiFetch(path, init));
  return res.status === 204 ? null : res.json();
}

/** The logged-in user's farmer profile, or null if they haven't set one up yet. */
export async function getMe() {
  try {
    return await json("/farmers/me");
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) return null;
    throw err;
  }
}

/** @param {{name: string, language: string, district?: string, lat?: number, lon?: number, crops: string[]}} body */
export function createFarmer(body) {
  return json("/farmers", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

/** @param {string} id */
export function getConversation(id) {
  return json(`/conversations/${id}`);
}

/** @param {string} messageId @param {1|-1} rating */
export function sendFeedback(messageId, rating) {
  return json("/feedback", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message_id: messageId, rating }),
  });
}

/** @param {string} farmerId */
export function getWeather(farmerId) {
  return json(`/weather/advice?farmer_id=${encodeURIComponent(farmerId)}`);
}

/** @param {string} farmerId @param {Blob} image @param {string} [crop] */
export function diagnose(farmerId, image, crop) {
  const form = new FormData();
  form.append("farmer_id", farmerId);
  if (crop) form.append("crop", crop);
  form.append("image", image, "leaf.jpg");
  return json("/diagnose", { method: "POST", body: form });
}

/**
 * Ask a question and receive the answer as it streams.
 * @param {{farmer_id: string, question: string, conversation_id?: string|null, client_id: string}} body
 * @param {(event: {type: string, [key: string]: any}) => void} onEvent  called for start, token and done
 */
export async function streamAsk(body, onEvent) {
  const res = await check(
    await apiFetch("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    })
  );
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let cut;
    while ((cut = buffer.indexOf("\n\n")) !== -1) {
      const block = buffer.slice(0, cut);
      buffer = buffer.slice(cut + 2);
      for (const line of block.split("\n")) {
        if (line.startsWith("data:")) onEvent(JSON.parse(line.slice(5)));
      }
    }
  }
}
