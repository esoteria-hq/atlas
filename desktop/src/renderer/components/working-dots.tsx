// Three dots moving: Atlas is at work on the thing they stand beside. The orb itself is the
// page's (`app/shell/PageOrb.tsx`), so work inside a page is marked with these.
export function WorkingDots() {
  return (
    <span aria-hidden="true" data-working-dots="" className="inline-flex items-center gap-[3px]">
      {[0, 150, 300].map((delay) => (
        <i
          key={delay}
          className="block size-[4px] rounded-full bg-ink-3 animate-[working-dot_1.2s_ease-in-out_infinite] motion-reduce:animate-none motion-reduce:opacity-50"
          style={{ animationDelay: `${delay}ms` }}
        />
      ))}
    </span>
  );
}
