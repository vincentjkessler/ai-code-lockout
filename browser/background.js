// Toolbar button opens the panel on the page; page alerts also become a Windows notification
// (so you see it even while you're in another tab).
chrome.action.onClicked.addListener((tab) => {
  if (tab && tab.id != null) chrome.tabs.sendMessage(tab.id, { type: "toggle-panel" }).catch(() => {});
});

chrome.runtime.onMessage.addListener((msg, sender) => {
  if (msg && msg.type === "caught") {
    chrome.notifications.create("aicl-" + Date.now(), {
      type: "basic",
      iconUrl: "icons/icon128.png",
      title: "The AI changed a locked file",
      message: msg.file + " was changed in " + (msg.site || "your project") + ". Open the tab to undo it.",
      priority: 2,
      requireInteraction: true
    });
    if (sender.tab && sender.tab.id != null) {
      chrome.action.setBadgeText({ tabId: sender.tab.id, text: "!" });
      chrome.action.setBadgeBackgroundColor({ tabId: sender.tab.id, color: "#d93025" });
    }
  }
});

chrome.notifications.onClicked.addListener((id) => chrome.notifications.clear(id));
