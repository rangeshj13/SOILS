/** One-time move of data saved under the app's old "km_" keys to the "soils_" keys. */
const KEYS = ["farmer", "conversation", "queue", "lang", "weather"];

if (typeof window !== "undefined") {
  try {
    for (const name of KEYS) {
      const old = localStorage.getItem(`km_${name}`);
      if (old !== null) {
        if (localStorage.getItem(`soils_${name}`) === null) localStorage.setItem(`soils_${name}`, old);
        localStorage.removeItem(`km_${name}`);
      }
    }
  } catch {}
}
