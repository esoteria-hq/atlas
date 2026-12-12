// Run with page.evaluate on the local server confirmation (320 × 568 or larger,
// default text size) and again on the Google connection page.
(() => {
  const page = document.body.innerText;
  if (page.includes("Connect to this Atlas?")) {
    for (const action of ["Back", "Connect", "Cancel"]) {
      const button = document.querySelector(
        `[role="button"][aria-label="${action}"]`,
      );
      const rect = button?.getBoundingClientRect();
      if (
        !rect ||
        rect.top < 0 ||
        rect.bottom > innerHeight ||
        rect.height < 44
      )
        throw new Error(`${action} must be fully visible and tappable`);
    }
    return "confirmation";
  }
  if (!page.includes("Sign in with Google"))
    throw new Error("Open the Google connection page");
  for (const label of ["Reads", "When you ask"])
    if (!page.includes(label))
      throw new Error(`Missing access label: ${label}`);
  return "Google";
})();
