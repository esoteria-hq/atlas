// What arrives in a chat while it is being written settles into its place once; what was already
// there when the chat opened is simply there.
import { type ReactNode, useState } from "react";
import { cn } from "../../lib/utils";
import "./hand.css";

export function Lands({
  when,
  className,
  children,
}: {
  when: boolean;
  className?: string | undefined;
  children: ReactNode;
}) {
  const [arrives] = useState(when);
  return <div className={cn(arrives && "lands", className)}>{children}</div>;
}
