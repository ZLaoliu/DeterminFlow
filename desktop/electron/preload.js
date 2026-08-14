/**
 * preload.js - 渲染进程桥（contextBridge）
 *
 * 仅暴露白名单 API：isDesktop / 版本 / onboarding / 更新 / 外链 / 文件路径。
 * contextIsolation 开启，渲染进程无法触达 Node。
 */
"use strict";

const { contextBridge, ipcRenderer, webUtils } = require("electron");

contextBridge.exposeInMainWorld("desktopBridge", {
  isDesktop: true,

  getAppVersion: () => ipcRenderer.invoke("desktop:get-version"),

  getOnboardingStatus: () => ipcRenderer.invoke("desktop:get-onboarding-status"),
  setOnboardingStatus: (status) =>
    ipcRenderer.invoke("desktop:set-onboarding-status", status),

  checkForUpdates: () => ipcRenderer.invoke("desktop:check-update"),
  downloadUpdate: () => ipcRenderer.invoke("desktop:download-update"),
  installUpdate: () => ipcRenderer.invoke("desktop:install-update"),
  onUpdateStatus: (cb) => {
    const listener = (_e, payload) => cb(payload);
    ipcRenderer.on("update:status", listener);
    return () => ipcRenderer.removeListener("update:status", listener);
  },
  onUpdateProgress: (cb) => {
    const listener = (_e, payload) => cb(payload);
    ipcRenderer.on("update:progress", listener);
    return () => ipcRenderer.removeListener("update:progress", listener);
  },

  openExternal: (url) => ipcRenderer.invoke("desktop:open-external", url),

  /** 从 File 对象取绝对路径（HTML5 DnD 用）。 */
  getPathForFile: (file) => {
    try {
      return webUtils.getPathForFile(file);
    } catch {
      return null;
    }
  },
});
