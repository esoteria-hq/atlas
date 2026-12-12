export function guard(initial: boolean) {
  let enabled = initial;
  let locked = initial;
  let generation = 0;
  return {
    locked: () => locked,
    enabled: () => enabled,
    background() {
      generation++;
      locked = enabled;
    },
    async authorize(check: () => Promise<boolean>, next = enabled) {
      const current = ++generation;
      if (!(await check()) || current !== generation) return false;
      enabled = next;
      locked = false;
      return true;
    },
  };
}
