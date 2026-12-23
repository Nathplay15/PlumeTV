// Remembers the pointer mode across pages, and closes windows.
"use strict";
chrome.runtime.onMessage.addListener((msg, sender, answer) => {
  (async () => {
    if (msg.do === "mode?") {
      const { pointer = false } = await chrome.storage.session.get("pointer");
      answer({ pointer });
    } else if (msg.do === "mode") {
      await chrome.storage.session.set({ pointer: msg.pointer });
      for (const tab of await chrome.tabs.query({}))
        chrome.tabs.sendMessage(tab.id, msg).catch(() => {});
      answer({});
    } else if (msg.do === "close") {
      // A window opened by the site goes away; the last one asks first.
      const tabs = await chrome.tabs.query({});
      if (tabs.length > 1 || msg.sure) await chrome.tabs.remove(sender.tab.id);
      answer({ last: tabs.length < 2 });
    }
  })();
  return true;
});
