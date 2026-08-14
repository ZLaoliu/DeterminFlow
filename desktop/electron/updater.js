/**
 * updater.js - 自动更新（Electron 主进程模块）
 *
 * electron-updater，GitHub feed 为主、Gitee 镜像回退（复刻 Tauri updater
 * 的双源策略）。事件经回调转发给 main，再经 webContents.send 通知渲染进程。
 */
"use strict";

const { EventEmitter } = require("node:events");

const GITHUB = { provider: "github", owner: "alikon-art", repo: "DeterminFlow" };
// Gitee 镜像：electron-updater 支持 generic provider 指向 latest.yml
const GITEE_FALLBACK_URL =
  "https://gitee.com/alikon-art/DeterminFlow/releases/download/latest/";

class Updater extends EventEmitter {
  constructor() {
    super();
    this.autoUpdater = null;
    this.currentFeed = null;
    this._init();
  }

  _init() {
    // 延迟 require，避免无 electron-updater 环境（如纯前端测试）直接报错
    const { autoUpdater } = require("electron-updater");
    this.autoUpdater = autoUpdater;
    this.autoUpdater.autoDownload = false;
    this.autoUpdater.autoInstallOnAppQuit = true;

    this.autoUpdater.on("checking-for-update", () =>
      this.emit("status", { phase: "checking" }));
    this.autoUpdater.on("update-available", (info) =>
      this.emit("status", {
        phase: "available",
        version: info.version,
        date: info.releaseDate,
        body: info.releaseNotes,
      }));
    this.autoUpdater.on("update-not-available", () =>
      this.emit("status", { phase: "up-to-date" }));
    this.autoUpdater.on("download-progress", (p) =>
      this.emit("progress", { percent: p.percent, transferred: p.transferred, total: p.total }));
    this.autoUpdater.on("update-downloaded", () =>
      this.emit("status", { phase: "downloaded" }));
    this.autoUpdater.on("error", (err) =>
      this.emit("error", err instanceof Error ? err : new Error(String(err))));
  }

  _setFeed(github) {
    if (this.currentFeed === github) return;
    this.currentFeed = github;
    if (github) {
      this.autoUpdater.setFeedURL(GITHUB);
    } else {
      this.autoUpdater.setFeedURL({
        provider: "generic",
        url: GITEE_FALLBACK_URL,
      });
    }
  }

  /** 检查更新；GitHub 失败自动回退 Gitee。 */
  async check() {
    if (!this.autoUpdater) throw new Error("更新模块不可用");
    this._setFeed(true);
    try {
      await this.autoUpdater.checkForUpdates();
    } catch (primaryError) {
      console.warn("[updater] GitHub feed 失败，回退 Gitee:", primaryError?.message);
      this._setFeed(false);
      await this.autoUpdater.checkForUpdates();
    }
  }

  async download() {
    if (!this.autoUpdater) throw new Error("更新模块不可用");
    await this.autoUpdater.downloadUpdate();
  }

  /** 安装并重启（调用前应停止后端）。 */
  installAndRestart() {
    if (!this.autoUpdater) throw new Error("更新模块不可用");
    this.autoUpdater.quitAndInstall(false, true);
  }
}

module.exports = { Updater };
