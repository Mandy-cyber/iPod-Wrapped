import { app, BrowserWindow, ipcMain, shell } from "electron";
import { ChildProcess, spawn } from "child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

process.env.APP_ROOT = path.join(__dirname, "..");
const VITE_DEV_SERVER_URL = process.env["VITE_DEV_SERVER_URL"];
const MAIN_DIST = path.join(process.env.APP_ROOT, "dist-electron");
const RENDERER_DIST = path.join(process.env.APP_ROOT, "dist");
const BACKEND_DIST = path.join(
  process.resourcesPath || path.join(process.env.APP_ROOT, ".."),
  "backend",
  "dist",
  "main"
);

process.env.VITE_PUBLIC = VITE_DEV_SERVER_URL
  ? path.join(process.env.APP_ROOT, "public")
  : RENDERER_DIST;

let win: BrowserWindow | null;
let backendProcess: ChildProcess | null = null;

function startBackend() {
  if (VITE_DEV_SERVER_URL || backendProcess) return;

  const backendExecutable =
    process.platform === "win32" ? "main.exe" : "main";
  const backendPath = path.join(BACKEND_DIST, backendExecutable);

  backendProcess = spawn(backendPath, [], {
    stdio: "pipe",
    env: { ...process.env },
  });

  backendProcess.stdout?.on("data", (data: Buffer) => {
    console.log(`[backend] ${data.toString().trim()}`);
  });

  backendProcess.stderr?.on("data", (data: Buffer) => {
    console.error(`[backend] ${data.toString().trim()}`);
  });

  backendProcess.on("close", (code: number | null) => {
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
    width: 1000,
    height: 700,
    webPreferences: {
      preload: path.join(__dirname, "preload.mjs"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  ipcMain.on("open-external", (_event, url: string) => {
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
