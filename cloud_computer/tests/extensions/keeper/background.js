// The manager's sign-in: the account in chrome.storage.local and a cached vault in IndexedDB,
// both kept on disk in the profile; the unlock only in chrome.storage.session, in memory.
// Set never to lock, it keeps what Bitwarden 2026.10.1 keeps for its vault timeout "Never".
// Like 1Password 8.12, its toolbar button opens its popup only while an account is signed in.
const USER = "5b1c3f0e-keeper-user";
const ACTIVE = "global_account_activeAccountId";
const TIMEOUT = `user_${USER}_vaultTimeoutSettings_vaultTimeout`;
const AUTO_KEY = `${USER}_user_auto`;

const wrapped = (value) => ({ __json__: true, value: JSON.stringify(value) });

function vault(write) {
  return new Promise((done) => {
    const opened = indexedDB.open("vault", 1);
    opened.onupgradeneeded = () => opened.result.createObjectStore("items");
    opened.onsuccess = () => {
      const store = opened.result.transaction("items", write ? "readwrite" : "readonly").objectStore("items");
      const asked = write ? store.put(write, "login") : store.get("login");
      asked.onsuccess = () => done(write || asked.result || null);
      asked.onerror = () => done(null);
    };
    opened.onerror = () => done(null);
  });
}

async function state() {
  const { account } = await chrome.storage.local.get("account");
  const login = await vault(null);
  let { unlocked } = await chrome.storage.session.get("unlocked");
  if (!unlocked && (await chrome.storage.local.get(AUTO_KEY))[AUTO_KEY]) {
    await chrome.storage.session.set({ unlocked: true });
    unlocked = true;
  }
  return { account: account && login ? account : null, unlocked: Boolean(unlocked) };
}

async function showPopup() {
  const now = await state();
  await chrome.action.setPopup({ popup: now.account ? "popup/index.html" : "" });
}

showPopup();

chrome.runtime.onMessage.addListener((message, _sender, answer) => {
  (async () => {
    if (message.signIn) {
      await chrome.storage.local.set({ account: message.signIn });
      await vault({ username: message.signIn, password: "keeper-secret-" + message.signIn });
      await chrome.storage.session.set({ unlocked: true });
      await showPopup();
    }
    if (message.unlock) await chrome.storage.session.set({ unlocked: true });
    if (message.neverLock) {
      await chrome.storage.local.set({
        [ACTIVE]: wrapped(USER),
        [TIMEOUT]: wrapped("never"),
        [AUTO_KEY]: wrapped("keeper-user-key"),
      });
    }
    if (message.fill) {
      const now = await state();
      answer(now.account && now.unlocked ? await vault(null) : null);
      return;
    }
    answer(await state());
  })();
  return true;
});
