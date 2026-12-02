// Whether the keys work, as main says it and each time that changes: Settings › Voice and keys and the
// window's health line read the one value (P45).
import { useEffect, useState } from "react";
import { HEALTHY, type KeysHealth } from "../../shared/key-health";

export function useKeysHealth(): KeysHealth {
  const [health, setHealth] = useState<KeysHealth>(HEALTHY);
  // eslint-disable-next-line effect-reads/no-restricted-syntax -- reads the keys' health, then follows main's event for it: one value main pushes
  useEffect(() => {
    let here = true;
    void window.atlas.keys.health().then((now) => {
      if (here) setHealth(now);
    });
    const off = window.atlas.keys.onHealth(setHealth);
    return () => {
      here = false;
      off();
    };
  }, []);
  return health;
}
