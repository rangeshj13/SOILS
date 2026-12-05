/** Small stroke icons, drawn inline so the app needs no icon font. */
const PATHS = {
  leaf: ["M5 19c0-8 6-13 14-14-1 8-6 14-14 14z", "M5 19l7-7"],
  chat: ["M4 5h16v11H9l-5 4z"],
  cloud: ["M7 18h10a4 4 0 0 0 0-8 6 6 0 0 0-11.5 1.5A3.5 3.5 0 0 0 7 18z"],
  send: ["M4 12l16-8-6 16-2-7z"],
  pin: ["M12 21s-7-6.2-7-11a7 7 0 0 1 14 0c0 4.8-7 11-7 11z", "M12 12.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z"],
  arrow: ["M5 12h14", "M13 6l6 6-6 6"],
  up: ["M7 10v11H3V10z", "M7 10l4-8a3 3 0 0 1 3 3v4h6l-2 12H7"],
  down: ["M17 14V3h4v11z", "M17 14l-4 8a3 3 0 0 1-3-3v-4H4L6 3h11"],
  doc: ["M4 4h11l5 5v11H4z", "M15 4v5h5"],
  clock: ["M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z", "M12 7v5l3 2"],
  info: ["M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z", "M12 8v5", "M12 16h.01"],
  camera: ["M4 8h3l2-3h6l2 3h3v11H4z", "M12 16.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7z"],
  drop: ["M12 3s6 7 6 11a6 6 0 0 1-12 0c0-4 6-11 6-11z"],
  wind: ["M3 8h11a3 3 0 1 0-3-3", "M3 12h15a3 3 0 1 1-3 3", "M3 16h7"],
  heat: ["M10 13V5a2 2 0 1 1 4 0v8a4 4 0 1 1-4 0z"],
  sun: ["M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8z", "M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M5.6 18.4L7 17M17 7l1.4-1.4"],
  rain: ["M7 15h10a4 4 0 0 0 0-8 6 6 0 0 0-11.5 1.5A3.5 3.5 0 0 0 7 15z", "M9 18l-1 2M13 18l-1 2M17 18l-1 2"],
  refresh: ["M20 11a8 8 0 1 0-2.3 5.7", "M20 4v7h-7"],
  plus: ["M12 5v14", "M5 12h14"],
  mic: ["M12 15a3 3 0 0 0 3-3V6a3 3 0 1 0-6 0v6a3 3 0 0 0 3 3z", "M19 11a7 7 0 0 1-14 0", "M12 18v3"],
  speaker: ["M4 9h4l5-4v14l-5-4H4z", "M16.5 8.5a5 5 0 0 1 0 7", "M19 6a8.5 8.5 0 0 1 0 12"],
  stop: ["M7 7h10v10H7z"],
  logout: ["M9 4H5v16h4", "M16 16l4-4-4-4", "M20 12H10"],
  phone: ["M7 3h10v18H7z", "M11 18h2"],
};

/** @param {{name: keyof typeof PATHS, size?: number, color?: string}} props */
export default function Icon({ name, size = 20, color = "currentColor" }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth="2"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {PATHS[name].map((d) => <path key={d} d={d} />)}
    </svg>
  );
}
