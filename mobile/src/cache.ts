export interface Storage {
  get(key: string): string | null;
  set(key: string, value: string | null): void;
  removeProfile(id: string): void;
}

export function namespace(db: Storage, id: string) {
  const key = (name: string) => id + "/" + name;
  return {
    get: (name: string) => db.get(key(name)),
    set: (name: string, value: string | null) => db.set(key(name), value),
    clear: () => db.removeProfile(id),
  };
}

export function createStorage(): Storage {
  const memory = new Map<string, string>();
  return {
    get: (key) => memory.get(key) ?? null,
    set: (key, value) => {
      if (value === null) memory.delete(key);
      else memory.set(key, value);
    },
    removeProfile: (id) => {
      for (const key of memory.keys())
        if (key.startsWith(id + "/")) memory.delete(key);
    },
  };
}
