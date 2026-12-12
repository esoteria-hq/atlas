import { encode } from "uqr";

/** A QR code: dark on white with a four-module margin, as a phone's camera needs. */
export function QrCode({
  text,
  label,
  className = "size-[184px]",
}: {
  text: string;
  label: string;
  className?: string;
}) {
  const code = encode(text, { ecc: "M", border: 4 });
  const dark = code.data.flatMap((row, y) =>
    row.flatMap((on, x) => (on ? [`M${x} ${y}h1v1h-1z`] : [])),
  );
  return (
    <svg
      role="img"
      aria-label={label}
      viewBox={`0 0 ${code.size} ${code.size}`}
      shapeRendering="crispEdges"
      className={`${className} flex-none rounded-inset`}
    >
      <rect width={code.size} height={code.size} fill="#ffffff" />
      <path d={dark.join("")} fill="#000000" />
    </svg>
  );
}
