export function guard(initial: boolean) {
  let enabled = initial;
  let locked = initial;
  let started = !initial;
  let generation = 0;
  return {
    started: () => started,
    locked: () => locked,
    enabled: () => enabled,
    background() {
      generation++;
      locked = enabled;
    },
    async authorize(check: () => Promise<boolean>, next = enabled) {
      const current = ++generation;
      if (!(await check()) || current !== generation) return false;
      started = true;
      enabled = next;
      locked = false;
      return true;
    },
  };
}

export function presentation(locked: boolean, inactive: boolean) {
  return locked ? "dismissed" : inactive ? "covered" : "visible";
}
