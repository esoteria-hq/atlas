// Expanded execution cards, registered while mounted so focused-window notices reach only unseen work.
const displayed = new Map<string, number>();

export function displayExecution(id: string): () => void {
  displayed.set(id, (displayed.get(id) ?? 0) + 1);
  return () => {
    const remaining = (displayed.get(id) ?? 1) - 1;
    if (remaining) displayed.set(id, remaining);
    else displayed.delete(id);
  };
}

export function displayedExecutions(): string[] {
  return [...displayed.keys()];
}
