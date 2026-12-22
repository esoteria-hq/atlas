// What a user can point at in a picture Atlas drew: the things its page names (`data-part`).

/** Runs in the page. Lays a grid over it and finds the named thing on top at each cell, looking
 * through anything unnamed, such as a texture over the whole picture. The runs are pairs: a name's
 * place counted from one, or 0 for nothing named, then how many cells it goes on for. */
export const PARTS = `(() => {
  const names = [];
  for (const each of document.querySelectorAll("[data-part]")) {
    const name = each.dataset.part.trim().slice(0, 60);
    if (name && !names.includes(name)) names.push(name);
  }
  if (!names.length || names.length > 200) return null;
  const reachable = document.createElement("style");
  reachable.textContent = "[data-part],[data-part] *{pointer-events:auto!important}";
  document.documentElement.append(reachable);
  const until = performance.now() + 5000;
  const cell = Math.max(innerWidth, innerHeight) / 120;
  const columns = Math.round(innerWidth / cell);
  const rows = Math.round(innerHeight / cell);
  const runs = [];
  for (let row = 0; row < rows; row++) {
    if (performance.now() > until) return null;
    for (let column = 0; column < columns; column++) {
      let part = 0;
      const x = ((column + 0.5) * innerWidth) / columns;
      const y = ((row + 0.5) * innerHeight) / rows;
      for (const each of document.elementsFromPoint(x, y)) {
        const named = each.closest("[data-part]");
        if (!named) continue;
        part = names.indexOf(named.dataset.part.trim().slice(0, 60)) + 1;
        break;
      }
      if (runs.at(-2) === part) runs[runs.length - 1]++;
      else runs.push(part, 1);
    }
  }
  reachable.remove();
  return { names, columns, rows, runs };
})()`;
