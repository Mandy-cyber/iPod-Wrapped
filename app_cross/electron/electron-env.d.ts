export interface ElectronAPI {
  sendNotification: (options: { title: string; body: string }) => void;
  openExternal: (url: string) => void;
}

declare global {
  interface Window {
    electron: ElectronAPI;
  }
}
