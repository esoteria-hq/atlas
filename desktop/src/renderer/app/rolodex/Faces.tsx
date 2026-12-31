// Faces as People draws them: a few standing together, and a company's mark.
import { Face } from "../../components/face";
import { cn } from "../../lib/utils";
import { initials } from "./people-words";

/** The first few of some people, each over the last; how many more is the caller's to say. */
export function FaceStack({
  names,
  most = 3,
  size = "s",
  className,
}: {
  names: readonly string[];
  most?: number;
  size?: "s" | "m" | "l";
  className?: string | undefined;
}) {
  if (names.length === 0) return null;
  return (
    <span
      aria-hidden="true"
      className={cn(
        "flex flex-none [&>*+*]:-ml-[3px] [&>*]:[outline:2px_solid_var(--color-paper-2)]",
        className,
      )}
    >
      {names.slice(0, most).map((name, i) => (
        <Face key={`${i}:${name}`} name={name} initials={initials(name)} size={size} />
      ))}
    </span>
  );
}

/** A company's mark: its letters on a square, where a person's are on a disc. */
export function CompanyMark({ name, size = "l" }: { name: string; size?: "s" | "m" | "l" | "xl" }) {
  return (
    <Face
      name={name}
      initials={initials(name)}
      size={size}
      className={
        size === "s" ? "rounded-[6px]!" : size === "xl" ? "rounded-[18px]!" : "rounded-[10px]!"
      }
    />
  );
}
