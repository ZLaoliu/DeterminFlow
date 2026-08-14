/**
 * main.js - DeterminFlow Electron 主进程
 *
 * 复刻 Tauri 壳全部行为：窗口、后端启停、启动页导航、adapter 注入、
 * 外链拦截、onboarding、自动更新、退出清理。数据目录保持
 * %LOCALAPPDATA%\io.determinflow.desktop 不变。
 */
"use strict";

const { app, BrowserWindow, ipcMain, shell, session } = require("electron");
const path = require("node:path");
const fs = require("node:fs");
const { BackendProcess } = require("./backend");
const { Updater } = require("./updater");
const { isAllowedExternalUrl } = require("./url-policy");

// ---------- 数据目录（与 Tauri 兼容，必须保持不变） ----------
const DATA_DIR_NAME = "io.determinflow.desktop";
const userDataPath = path.join(
  process.env.LOCALAPPDATA || path.join(process.env.USERPROFILE || "", "AppData", "Local"),
  DATA_DIR_NAME,
);
app.setPath("userData", userDataPath);

const ONBOARDING_FILE = path.join(userDataPath, "desktop-onboarding-v1");
const ONBOARDING_VALUES = new Set(["pending", "complete"]);

// ---------- 单实例 ----------
const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    const win = mainWindow;
    if (win) {
      if (win.isMinimized()) win.restore();
      win.focus();
    }
  });
}

let mainWindow = null;
let backend = null;
let updater = null;

// ---------- 外部链接白名单（见 url-policy.js） ----------
function readAdapterSource() {
  try {
    const p = path.join(__dirname, "..", "ui", "desktop-adapter.js");
    return fs.readFileSync(p, "utf-8");
  } catch {
    return null;
  }
}

// ---------- onboarding（复刻 onboarding.rs） ----------
function getOnboardingStatus() {
  try {
    const value = fs.readFileSync(ONBOARDING_FILE, "utf-8").trim();
    return ONBOARDING_VALUES.has(value) ? value : null;
  } catch {
    return null;
  }
}

function setOnboardingStatus(status) {
  if (!ONBOARDING_VALUES.has(status)) throw new Error(`非法 onboarding 状态: ${status}`);
  fs.mkdirSync(path.dirname(ONBOARDING_FILE), { recursive: true });
  fs.writeFileSync(ONBOARDING_FILE, status, "utf-8");
  return status;
}

// ---------- 后端管理 ----------
async function startBackend() {
  backend = new BackendProcess();
  const url = await backend.start(app);
  return url;
}

function stopBackend() {
  backend?.stop();
}

// ---------- CSP（等价 Tauri，仅对本地后端页面生效） ----------
function installCsp() {
  session.defaultSession.webRequest.onHeadersReceived((details, callback) => {
    const url = new URL(details.url);
    if (url.protocol === "http:" && /^(127\.0\.0\.1|localhost|\[::1\])$/.test(url.hostname)) {
      callback({
        responseHeaders: {
          ...details.responseHeaders,
          "Content-Security-Policy": [
            "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'",
          ],
        },
      });
      return;
    }
    callback({ responseHeaders: details.responseHeaders });
  });
}

// ---------- 创建窗口 ----------
function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 920,
    minWidth: 1024,
    minHeight: 700,
    title: "DeterminFlow",
    show: false,
    backgroundColor: "#0b0d11",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false, // webUtils.getPathForFile 需要（sandbox 下不可用）
      webSecurity: true,
    },
  });
  mainWindow.setMenuBarVisibility(false);
  mainWindow.once("ready-to-show", () => mainWindow?.show());
  mainWindow.on("closed", () => {
    mainWindow = null;
  });

  // 外链拦截：一律 Deny + 白名单走系统浏览器
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (isAllowedExternalUrl(url)) {
      void shell.openExternal(url);
    }
    return { action: "deny" };
  });
  mainWindow.webContents.on("will-navigate", (event, url) => {
    const current = mainWindow?.webContents.getURL() ?? "";
    if (url !== current && isAllowedExternalUrl(url) && !/^http:\/\/127\.0\.0\.1/.test(url)) {
      event.preventDefault();
      void shell.openExternal(url);
    }
  });

  // adapter 注入：导航到本地后端页面时执行（等价 Tauri initialization_script）
  const adapterSource = readAdapterSource();
  if (adapterSource) {
    mainWindow.webContents.on("did-navigate", (event, url) => {
      try {
        const u = new URL(url);
        if (/^(127\.0\.0\.1|localhost|\[::1\])$/.test(u.hostname)) {
          mainWindow?.webContents.executeJavaScript(adapterSource).catch(() => {});
        }
      } catch {
        /* ignore */
      }
    });
  }

  // 启动页（__dirname 相对定位，兼容不同启动方式）
  mainWindow.loadFile(path.join(__dirname, "..", "ui", "index.html"));
  return mainWindow;
}

function showBackendError(message) {
  mainWindow?.webContents.executeJavaScript(
    `window.showBackendError && window.showBackendError(${JSON.stringify(message)})`,
  ).catch(() => {});
}

// ---------- IPC ----------
function ensureUpdater() {
  if (!updater) {
    updater = new Updater();
    const send = (channel) => (payload) => {
      mainWindow?.webContents.send(channel, payload);
    };
    updater.on("status", send("update:status"));
    updater.on("progress", send("update:progress"));
    updater.on("error", (err) => send("update:status")({ phase: "error", message: err.message }));
  }
  return updater;
}

function registerIpc() {
  ipcMain.handle("desktop:get-version", () => app.getVersion());
  ipcMain.handle("desktop:get-onboarding-status", () => getOnboardingStatus());
  ipcMain.handle("desktop:set-onboarding-status", (_e, status) => setOnboardingStatus(status));
  ipcMain.handle("desktop:check-update", async () => ensureUpdater().check());
  ipcMain.handle("desktop:download-update", async () => ensureUpdater().download());
  ipcMain.handle("desktop:install-update", () => {
    stopBackend();
    ensureUpdater().installAndRestart();
  });
  ipcMain.handle("desktop:open-external", (_e, url) => {
    if (isAllowedExternalUrl(url)) return shell.openExternal(url);
    throw new Error("不允许打开该链接");
  });
}

// ---------- 启动 ----------
async function bootstrap() {
  registerIpc();
  installCsp();

  const devUrl = process.env.DETERMINFLOW_DEV_URL;
  createWindow();
  if (devUrl) {
    // 开发模式：不启后端，直接加载 vite dev server
    await mainWindow.loadURL(devUrl);
    return;
  }

  try {
    const url = await startBackend();
    await mainWindow.loadURL(url);
  } catch (err) {
    console.error("[main] 后端启动失败:", err);
    showBackendError(err instanceof Error ? err.message : String(err));
  }
}

// ---------- 生命周期 ----------
app.whenReady().then(bootstrap);

app.on("before-quit", () => {
  stopBackend();
});

// 更新安装/退出时也清理后端
app.on("will-quit", () => {
  stopBackend();
});

app.on("window-all-closed", () => {
  stopBackend();
  app.quit();
});

module.exports = { isAllowedExternalUrl, getOnboardingStatus, setOnboardingStatus };
