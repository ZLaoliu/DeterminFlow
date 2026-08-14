import {
  DESKTOP_ONBOARDING_COMPLETE_VALUE,
  DESKTOP_ONBOARDING_PENDING_VALUE,
} from "./firstRunOnboardingModel";

/**
 * 桌面 onboarding 状态读写。
 * Electron 壳：window.desktopBridge.getOnboardingStatus / setOnboardingStatus
 * （preload contextBridge 注入）；旧 Tauri 壳：invoke 命令；浏览器：回退 null。
 */

interface DesktopBridgeLike {
  getOnboardingStatus?: () => Promise<string | null>;
  setOnboardingStatus?: (status: string) => Promise<unknown>;
}

function bridge(): DesktopBridgeLike | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { desktopBridge?: DesktopBridgeLike };
  return w.desktopBridge ?? null;
}

async function readStatus(): Promise<string | null> {
  const b = bridge();
  if (!b?.getOnboardingStatus) return null;
  return b.getOnboardingStatus();
}

async function writeStatus(status: string): Promise<void> {
  const b = bridge();
  if (!b?.setOnboardingStatus) return;
  await b.setOnboardingStatus(status);
}

export async function ensureDesktopOnboardingStatus(): Promise<string> {
  const status = await readStatus();
  if (status === DESKTOP_ONBOARDING_COMPLETE_VALUE) return status;
  await writeStatus(DESKTOP_ONBOARDING_PENDING_VALUE);
  return DESKTOP_ONBOARDING_PENDING_VALUE;
}

export async function markDesktopOnboardingComplete(): Promise<void> {
  await writeStatus(DESKTOP_ONBOARDING_COMPLETE_VALUE);
}

export async function completeDesktopOnboarding({
  desktopRuntime,
  previewRequested,
  showApp,
}: {
  desktopRuntime: boolean;
  previewRequested: boolean;
  showApp: () => void;
}): Promise<void> {
  if (desktopRuntime && !previewRequested) {
    await markDesktopOnboardingComplete();
  }
  showApp();
}
