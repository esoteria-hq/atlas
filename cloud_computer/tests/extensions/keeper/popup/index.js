// Its popup settles as both managers' do: Bitwarden's routes itself; 1Password 8.12's marks the
// page `locked` in every view but Unlocked and shows `.loadingConfig` until its view arrives.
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
