import { useEffect, useState } from "react";

/** What `read` says of the page's sheet as it stands, read again each time it is sized anew. */
export function useAsSized<T>(read: () => T): T {
  const [now, setNow] = useState(read);
  useEffect(() => {
    const sheet = document.querySelector("[data-sheet]");
    if (!sheet) return;
    const sized = new ResizeObserver(() => setNow(read()));
    sized.observe(sheet);
    return () => sized.disconnect();
  }, [read]);
  return now;
}
