/** The farmer profile, kept on the phone so the app opens straight to chat. */
import "@/lib/storageMigration";
const KEY = "soils_farmer";

/** @returns {{id: string, name: string, language: string, district?: string, crops: string[]} | null} */
export function getFarmer() {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

/** @param {object} farmer */
export function saveFarmer(farmer) {
  try {
    localStorage.setItem(KEY, JSON.stringify(farmer));
  } catch {}
}

export function clearFarmer() {
  try {
    localStorage.removeItem(KEY);
  } catch {}
}
