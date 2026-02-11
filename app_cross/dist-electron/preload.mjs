"use strict";
const electron = require("electron");
electron.contextBridge.exposeInMainWorld("electron", {
  sendNotification: ({ title, body }) => {
    new Notification(title, { body });
  },
  openExternal: (url) => {
    electron.ipcRenderer.send("open-external", url);
  }
});
