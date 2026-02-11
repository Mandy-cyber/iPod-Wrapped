import { app, BrowserWindow, ipcMain, shell } from "electron";
import { spawn } from "child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";
const __dirname$1 = path.dirname(fileURLToPath(import.meta.url));
process.env.APP_ROOT = path.join(__dirname$1, "..");
const VITE_DEV_SERVER_URL = process.env["VITE_DEV_SERVER_URL"];
path.join(process.env.APP_ROOT, "dist-electron");
const RENDERER_DIST = path.join(process.env.APP_ROOT, "dist");
const BACKEND_DIST = path.join(
  process.resourcesPath || path.join(process.env.APP_ROOT, ".."),
  "backend",
  "dist",
  "main"
);
process.env.VITE_PUBLIC = VITE_DEV_SERVER_URL ? path.join(process.env.APP_ROOT, "public") : RENDERER_DIST;
let win;
let backendProcess = null;
function startBackend() {
  var _a, _b;
  if (VITE_DEV_SERVER_URL || backendProcess) return;
  const backendExecutable = process.platform === "win32" ? "main.exe" : "main";
  const backendPath = path.join(BACKEND_DIST, backendExecutable);
  backendProcess = spawn(backendPath, [], {
    stdio: "pipe",
    env: { ...process.env }
  });
  (_a = backendProcess.stdout) == null ? void 0 : _a.on("data", (data) => {
    console.log(`[backend] ${data.toString().trim()}`);
  });
  (_b = backendProcess.stderr) == null ? void 0 : _b.on("data", (data) => {
    console.error(`[backend] ${data.toString().trim()}`);
  });
  backendProcess.on("close", (code) => {
    console.log(`[backend] exited with code ${code}`);
    backendProcess = null;
  });
}
function killBackend() {
  if (backendProcess) {
    backendProcess.kill();
    backendProcess = null;
  }
}
function createWindow() {
  win = new BrowserWindow({
    width: 1e3,
    height: 700,
    webPreferences: {
      preload: path.join(__dirname$1, "preload.mjs"),
      contextIsolation: true,
      nodeIntegration: false
    }
  });
  ipcMain.on("open-external", (_event, url) => {
    shell.openExternal(url);
  });
  if (VITE_DEV_SERVER_URL) {
    win.loadURL(VITE_DEV_SERVER_URL);
  } else {
    win.setMenuBarVisibility(false);
    win.loadFile(path.join(RENDERER_DIST, "index.html"));
  }
}
app.on("window-all-closed", () => {
  killBackend();
  if (process.platform !== "darwin") {
    app.quit();
    win = null;
  }
});
app.on("activate", () => {
  if (BrowserWindow.getAllWindows().length === 0) {
    createWindow();
  }
});
app.whenReady().then(() => {
  startBackend();
  createWindow();
});
process.on("SIGINT", () => {
  killBackend();
  process.exit();
});
process.on("SIGTERM", () => {
  killBackend();
  process.exit();
});
