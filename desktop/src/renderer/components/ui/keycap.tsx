// A key the user presses, drawn as old Atlas's solid keycap tile (paper.css `.kc`). `taught`: the
// key is being taught where it is printed (a card's say line): it pulses.
import { cn } from "@renderer/lib/utils";

export function Keycap({
  children,
  className,
  taught = false,
}: {
  children: string;
  className?: string;
  taught?: boolean;
}) {
  return <kbd className={cn("kc", taught && "animate-key-taught", className)}>{children}</kbd>;
}
