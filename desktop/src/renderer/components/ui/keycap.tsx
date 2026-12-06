// A key the user presses, drawn as old Atlas's solid keycap tile; `taught` pulses it where it is
// taught.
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
