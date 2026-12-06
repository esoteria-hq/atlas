// Every tab of Atlas's own Chrome is Atlas's: each window keeps its tabs in one group named Atlas.
// A tab the user takes out of the group stays out.
const TITLE = "Atlas";

async function mark(tab) {
  if (tab.id === undefined || tab.groupId !== chrome.tabGroups.TAB_GROUP_ID_NONE) return;
  const [group] = await chrome.tabGroups.query({ windowId: tab.windowId, title: TITLE });
  if (group) {
    await chrome.tabs.group({ groupId: group.id, tabIds: tab.id });
    return;
  }
  const made = await chrome.tabs.group({
    createProperties: { windowId: tab.windowId },
    tabIds: tab.id,
  });
  await chrome.tabGroups.update(made, { title: TITLE, color: "blue", collapsed: false });
}

// A tab that can't be grouped (a popup window's) stays as it is.
const marked = (tab) => mark(tab).catch(() => undefined);

chrome.tabs.onCreated.addListener(marked);
chrome.tabs.query({}).then(async (tabs) => {
  for (const tab of tabs) await marked(tab);
});
