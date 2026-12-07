// Every tab of Atlas's own Chrome is Atlas's: each window keeps its tabs in one group named Atlas.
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

// One tab at a time, so two opened at once never make two groups. A tab that can't be grouped (a
// popup window's) stays as it is.
let marking = Promise.resolve();
const marked = (tab) => {
  marking = marking.then(() => mark(tab)).catch(() => undefined);
  return marking;
};

chrome.tabs.onCreated.addListener(marked);
chrome.tabs.query({}).then((tabs) => tabs.forEach(marked));
