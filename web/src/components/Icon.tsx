const p = {
  bell: "M10 5V3a2 2 0 0 1 4 0v2M4 17c4-4-1-12 8-12s4 8 8 12v1H4zm5 3q3 5 6 0M2 9l-1-2m21 2 1-2",
  random:
    "M2 6h3c5 0 8 12 13 12h4m-4-4 4 4-4 4M2 18h3c2 0 4-2 5-4m4-5c1-2 3-3 5-3h3m-4-4 4 4-4 4",
  back: "M21 12H3m7-7-7 7 7 7",
  go: "M3 12h18m-7-7 7 7-7 7",
  sound: "M3 9v6h5l9 5V4L8 9H3zm5 6 2 6M20 8q4 4 0 8",
  mute: "M3 9v6h5l9 5V4L8 9H3zM16 9l6 6M22 9l-6 6",
  search: "M20 20l-5-5M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0",
  play: "M6 4l13 8-13 8z",
  menu: "M3 5h18M3 12h18M3 19h18",
};
export function Crest() {
  return (
    <svg width="46" height="30" viewBox="0 0 56 33" fill="currentColor">
      <path d="M0 3h17l6 6H7zm5 8h15l4 5H12zm6 7h12l4 5h-9zM56 3H39l-6 6h16zm-5 8H36l-4 5h12zm-6 7H33l-4 5h9z" />
      <path d="M18 2h8l2 4 2-4h8l-10 19zM22 26l6 6 6-6-6 2z" />
    </svg>
  );
}
export function Icon({ name }: { name: keyof typeof p }) {
  return (
    <svg
      aria-hidden="true"
      width="19"
      height="19"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeLinejoin="round"
      strokeWidth="1.8"
    >
      <path d={p[name]} />
    </svg>
  );
}
