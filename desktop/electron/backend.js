/**
 * backend.js - 后端进程管理（Electron 主进程模块）
 *
 * 复刻 Tauri 壳的 backend.rs 行为：
 * - 随机端口分配
 * - spawn determinflow-backend.exe --port <port> --user-data-dir <userData>
 * - 健康轮询 /api/system/status，就绪后返回 URL
 * - 退出时 taskkill /T /F 杀进程树
 */
"use strict";

const { spawn, exec } = require("node:child_process");
const net = require("node:net");
const path = require("node:path");
const fs = require("node:fs");

/** 取一个随机空闲端口（对齐 Tauri reserve_local_port）。 */
function reservePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.listen(0, "127.0.0.1", () => {
      const { port } = server.address();
      server.close(() => resolve(port));
    });
    server.on("error", reject);
  });
}

/** 解析后端可执行文件路径。 */
function resolveBackendPath(app) {
  const fromEnv = process.env.DETERMINFLOW_DESKTOP_BACKEND;
  if (fromEnv && fs.existsSync(fromEnv)) return fromEnv;
  // 打包后：resources/runtime/backend/determinflow-backend.exe
  const packaged = path.join(
    process.resourcesPath,
    "runtime",
    "backend",
    "determinflow-backend.exe",
  );
  if (fs.existsSync(packaged)) return packaged;
  // 开发环境（仓库内）：desktop/python 构建产物兜底
  const dev = path.join(
    app.getAppPath(),
    "..",
    "desktop",
    ".build",
    "dist",
    "backend",
    "determinflow-backend.exe",
  );
  return fs.existsSync(dev) ? dev : packaged;
}

/** 将 backend 目录加入 PATH（后端可能调用 python.exe 等同目录程序）。 */
function prependBackendDirToPath(backendPath, app) {
  const dir = path.dirname(backendPath);
  const current = process.env.PATH || "";
  if (!current.split(path.delimiter).includes(dir)) {
    process.env.PATH = `${dir}${path.delimiter}${current}`;
  }
}

class BackendProcess {
  constructor() {
    this.child = null;
    this.port = null;
    this.url = null;
    this.logStream = null;
  }

  async start(app) {
    const port = await reservePort();
    const backendPath = resolveBackendPath(app);
    if (!fs.existsSync(backendPath)) {
      throw new Error(`后端不存在: ${backendPath}`);
    }
    prependBackendDirToPath(backendPath, app);

    const userDataPath = app.getPath("userData");
    const logsDir = path.join(userDataPath, "logs");
    fs.mkdirSync(logsDir, { recursive: true });
    this.logStream = fs.createWriteStream(
      path.join(logsDir, "backend-console.log"),
      { flags: "a", encoding: "utf-8" },
    );

    this.port = port;
    this.url = `http://127.0.0.1:${port}`;
    this.child = spawn(
      backendPath,
      ["--port", String(port), "--user-data-dir", userDataPath],
      {
        windowsHide: true,
        stdio: ["ignore", "pipe", "pipe"],
        env: { ...process.env, PYTHONUTF8: "1" },
      },
    );
    this.child.stdout?.pipe(this.logStream);
    this.child.stderr?.pipe(this.logStream);
    this.child.on("exit", (code) => {
      this.child = null;
      console.log(`[backend] 进程退出 code=${code}`);
    });

    await this.waitReady();
    return this.url;
  }

  /** 轮询 /api/system/status，250ms 间隔，60s 超时。 */
  async waitReady(timeoutMs = 60_000) {
    const deadline = Date.now() + timeoutMs;
    let lastError = null;
    while (Date.now() < deadline) {
      if (!this.child) {
        throw new Error("后端进程已提前退出");
      }
      try {
        const res = await fetch(`${this.url}/api/system/status`);
        if (res.ok) return true;
      } catch (err) {
        lastError = err;
      }
      await new Promise((r) => setTimeout(r, 250));
    }
    throw new Error(`后端启动超时: ${lastError?.message ?? "unknown"}`);
  }

  /** 停止后端：taskkill 杀进程树 + 兜底 kill。 */
  stop() {
    const child = this.child;
    if (!child || child.killed) return;
    const pid = child.pid;
    if (process.platform === "win32") {
      try {
        exec(`taskkill /PID ${pid} /T /F`, () => {});
      } catch {
        /* 忽略 */
      }
    } else {
      child.kill("SIGTERM");
    }
    this.child = null;
  }

  get isRunning() {
    return this.child !== null;
  }
}

module.exports = { BackendProcess, reservePort, resolveBackendPath };
