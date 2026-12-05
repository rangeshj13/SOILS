/**
 * Questions asked without a network wait here (in localStorage) and are sent
 * when the phone comes back online. Each keeps its client_id, so a resend never
 * creates a duplicate answer on the server.
 */
const KEY = "soils_queue";

/** @typedef {{clientId: string, question: string, conversationId: string|null, queuedAt: number}} QueuedQuestion */

/** @returns {QueuedQuestion[]} */
export function readQueue() {
  try {
    return JSON.parse(localStorage.getItem(KEY) || "[]");
  } catch {
    return [];
  }
}

/** @param {QueuedQuestion[]} items */
function writeQueue(items) {
  try {
    localStorage.setItem(KEY, JSON.stringify(items));
  } catch {}
}

/** @param {QueuedQuestion} item */
export function enqueue(item) {
  const items = readQueue().filter((q) => q.clientId !== item.clientId);
  items.push(item);
  writeQueue(items);
}

/** @param {string} clientId */
export function dequeue(clientId) {
  writeQueue(readQueue().filter((q) => q.clientId !== clientId));
}
