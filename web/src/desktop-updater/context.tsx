import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import {
  DESKTOP_UPDATE_LAST_CHECK_KEY,
  describeUpdateError,
  isDesktopRuntime,
  shouldAutoCheckForUpdate,
} from "../lib/desktop-update";
import {
  DesktopUpdateContext,
  type DesktopUpdateContextValue,
  type DesktopUpdateInfo,
  type DesktopUpdatePhase,
} from "./context-value";

/**
 * 桌面桥（preload contextBridge 注入）。更新流程：
 * checkForUpdates() 触发主进程检查，结果经 onUpdateStatus 事件回调；
 * downloadUpdate() 下载（进度经 onUpdateProgress），installUpdate() 安装重启。
 */
interface DesktopBridge {
  isDesktop: boolean;
  getAppVersion: () => Promise<string>;
  checkForUpdates: () => Promise<unknown>;
  downloadUpdate: () => Promise<unknown>;
  installUpdate: () => Promise<unknown>;
  onUpdateStatus: (cb: (s: {
    phase: string;
    version?: string;
    date?: string;
    body?: unknown;
    message?: string;
  }) => void) => () => void;
  onUpdateProgress: (cb: (p: { percent?: number }) => void) => () => void;
}

function bridge(): DesktopBridge | null {
  const w = window as unknown as { desktopBridge?: DesktopBridge };
  return w.desktopBridge ?? null;
}

function readLastCheck(): string | null {
  try {
    return window.localStorage.getItem(DESKTOP_UPDATE_LAST_CHECK_KEY);
  } catch {
    return null;
  }
}

function rememberSuccessfulCheck(): void {
  try {
    window.localStorage.setItem(DESKTOP_UPDATE_LAST_CHECK_KEY, String(Date.now()));
  } catch {
    // A blocked localStorage must not disable updates for the desktop app.
  }
}

export function DesktopUpdateProvider({ children }: { children: ReactNode }) {
  const enabled = isDesktopRuntime();
  const [phase, setPhase] = useState<DesktopUpdatePhase>(enabled ? "idle" : "disabled");
  const [currentVersion, setCurrentVersion] = useState<string | null>(null);
  const [update, setUpdate] = useState<DesktopUpdateInfo | null>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [noticeDismissed, setNoticeDismissed] = useState(false);
  const checkInFlight = useRef(false);
  const unsubscribers = useRef<Array<() => void>>([]);

  // 订阅主进程更新事件（一次性注册，桥是常驻的）
  useEffect(() => {
    if (!enabled) return;
    const b = bridge();
    if (!b) return;
    const unsubStatus = b.onUpdateStatus((s) => {
      if (s.phase === "available") {
        setUpdate({
          version: s.version ?? "",
          date: s.date,
          body: typeof s.body === "string" ? s.body : undefined,
        });
        setNoticeDismissed(false);
        setPhase("available");
      } else if (s.phase === "up-to-date") {
        setUpdate(null);
        setPhase("up-to-date");
      } else if (s.phase === "downloaded") {
        setProgress(100);
        setPhase("installing");
      } else if (s.phase === "error") {
        setPhase("error");
        setError(describeUpdateError(new Error(s.message || "更新失败")));
      }
    });
    const unsubProgress = b.onUpdateProgress((p) => {
      if (p.percent !== undefined) setProgress(Math.round(p.percent));
    });
    unsubscribers.current = [unsubStatus, unsubProgress];
    return () => {
      unsubscribers.current.forEach((unsub) => unsub());
      unsubscribers.current = [];
    };
  }, [enabled]);

  const performCheck = useCallback(async (silent: boolean) => {
    if (!enabled || checkInFlight.current) return;
    checkInFlight.current = true;
    setPhase("checking");
    setError(null);
    setProgress(null);

    try {
      const b = bridge();
      if (!b) throw new Error("桌面桥不可用");
      setCurrentVersion(await b.getAppVersion());
      await b.checkForUpdates();
      rememberSuccessfulCheck();
    } catch (caught) {
      if (silent) {
        setPhase("idle");
        setError(null);
      } else {
        setPhase("error");
        setError(describeUpdateError(caught));
      }
    } finally {
      checkInFlight.current = false;
    }
  }, [enabled]);

  const checkForUpdates = useCallback(
    () => performCheck(false),
    [performCheck],
  );

  const installUpdate = useCallback(async () => {
    if (!enabled) return;
    const b = bridge();
    if (!b) return;

    setPhase("downloading");
    setProgress(0);
    setError(null);

    try {
      await b.downloadUpdate();
      // 下载完成（update-downloaded → status downloaded → phase installing）
      await b.installUpdate();
    } catch (caught) {
      setPhase("available");
      setProgress(null);
      setError(describeUpdateError(caught));
    }
  }, [enabled]);

  useEffect(() => {
    if (!enabled) return;
    if (shouldAutoCheckForUpdate(readLastCheck())) {
      void performCheck(true);
      return;
    }
    void bridge()
      ?.getAppVersion()
      .then(setCurrentVersion)
      .catch(() => undefined);
  }, [enabled, performCheck]);

  const value = useMemo<DesktopUpdateContextValue>(() => ({
    enabled,
    phase,
    currentVersion,
    update,
    progress,
    error,
    noticeDismissed,
    checkForUpdates,
    installUpdate,
    dismissNotice: () => setNoticeDismissed(true),
  }), [
    checkForUpdates,
    currentVersion,
    enabled,
    error,
    installUpdate,
    noticeDismissed,
    phase,
    progress,
    update,
  ]);

  return (
    <DesktopUpdateContext.Provider value={value}>
      {children}
    </DesktopUpdateContext.Provider>
  );
}
