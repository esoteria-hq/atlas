// Its popup settles as both managers' do. Bitwarden's routes itself: signed out, locked,
// unlocked. 1Password's (Popup.tsx in 8.12) shows `.loadingConfig` in its #root until its view
// arrives, marks the page `locked` in every view but Unlocked, and draws the Unlocked view with
// its `bevel_ripples` symbol.
const root = document.getElementById("root");
document.documentElement.classList.add("locked");
root.innerHTML = '<div class="loadingConfig"></div>';
chrome.runtime.sendMessage({}, (now) => {
  location.hash = !now.account ? "#/login" : now.unlocked ? "#/tabs/vault" : "#/lock";
  if (now.unlocked) {
    document.documentElement.classList.remove("locked");
    root.innerHTML = '<svg width="0" height="0"><symbol id="bevel_ripples"></symbol></svg>';
  } else root.innerHTML = "<main>Unlock</main>";
});
