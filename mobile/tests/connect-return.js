// On a fresh Connect screen, run in Playwright via page.evaluate.
(async () => {
  const field = document.querySelector('input[aria-label="Connect code"]');
  const server = "https://new.example.org";
  const code = btoa(
    JSON.stringify({ server_url: server, ticket: "x".repeat(43) }),
  )
    .replace(/=+$/, "")
    .replaceAll("+", "-")
    .replaceAll("/", "_");
  // Return carries the final native value before the last change has rendered.
  field.focus();
  field.value = "atlas_pair1_" + code;
  field.dispatchEvent(
    new KeyboardEvent("keydown", { key: "Enter", bubbles: true }),
  );
  await new Promise(requestAnimationFrame);
  if (!document.body.innerText.includes(server))
    throw new Error(
      "Return did not open confirmation for the submitted Atlas.",
    );
})();
