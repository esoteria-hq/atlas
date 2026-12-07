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

let lastMarked = Promise.resolve();
const markAfterTheLast = (tab) => {
  const markedOrUngroupable = lastMarked.then(() => mark(tab)).catch(() => undefined);
  lastMarked = markedOrUngroupable;
  return markedOrUngroupable;
};

chrome.tabs.onCreated.addListener(markAfterTheLast);
chrome.tabs.query({}).then((tabs) => tabs.forEach(markAfterTheLast));
