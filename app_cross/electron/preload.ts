import { contextBridge, ipcRenderer } from "electron";

contextBridge.exposeInMainWorld("electron", {
  sendNotification: ({ title, body }: { title: string; body: string }) => {
    new Notification(title, { body });
  },
  openExternal: (url: string) => {
    ipcRenderer.send("open-external", url);
  },
});
