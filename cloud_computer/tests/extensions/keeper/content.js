// A test page signs in, unlocks or sets it never to lock by its address; a focused field opens the inline menu with
// ArrowDown, and Enter fills the login into the page's username and password fields.
const asked = new URLSearchParams(location.search);
if (asked.get("keeper-sign-in")) chrome.runtime.sendMessage({ signIn: asked.get("keeper-sign-in") });
if (asked.has("keeper-unlock")) chrome.runtime.sendMessage({ unlock: true });
if (asked.has("keeper-never-lock")) chrome.runtime.sendMessage({ neverLock: true });
let menuOpen = false;
document.addEventListener("keydown", (event) => {
  if (!event.isTrusted || !(event.target instanceof HTMLInputElement)) return;
  if (event.key === "ArrowDown") menuOpen = true;
  else if (event.key === "Enter" && menuOpen) {
    event.preventDefault();
    menuOpen = false;
    chrome.runtime.sendMessage({ fill: true }, (login) => {
      if (!login) return;
      for (const field of document.querySelectorAll("input")) {
        const value = field.type === "password" ? login.password : login.username;
        if (field.type === "password" || field.autocomplete === "username") {
          field.value = value;
          field.dispatchEvent(new Event("input", { bubbles: true }));
        }
      }
    });
  } else menuOpen = false;
}, true);
