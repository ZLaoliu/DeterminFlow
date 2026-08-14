import assert from "node:assert/strict";
import test from "node:test";

import {
  DESKTOP_ONBOARDING_COMPLETE_VALUE,
  DESKTOP_ONBOARDING_PENDING_VALUE,
} from "./firstRunOnboardingModel";
import {
  completeDesktopOnboarding,
  ensureDesktopOnboardingStatus,
  markDesktopOnboardingComplete,
} from "./desktopOnboarding";

/** 在 node 测试环境模拟 window.desktopBridge。 */
function withBridge(bridge: unknown, fn: () => Promise<void>) {
  const prevWindow = (globalThis as unknown as { window?: unknown }).window;
  (globalThis as unknown as { window?: unknown }).window = {
    desktopBridge: bridge,
  } as unknown as Window;
  return fn().finally(() => {
    if (prevWindow === undefined) {
      delete (globalThis as unknown as { window?: unknown }).window;
    } else {
      (globalThis as unknown as { window?: unknown }).window = prevWindow;
    }
  });
}

test("a desktop upgrade without state is marked pending", async () => {
  const calls: string[] = [];
  await withBridge(
    {
      getOnboardingStatus: async () => {
        calls.push("get");
        return null;
      },
      setOnboardingStatus: async (status: string) => {
        calls.push(`set:${status}`);
      },
    },
    async () => {
      const status = await ensureDesktopOnboardingStatus();
      assert.equal(status, DESKTOP_ONBOARDING_PENDING_VALUE);
      assert.deepEqual(calls, [
        "get",
        `set:${DESKTOP_ONBOARDING_PENDING_VALUE}`,
      ]);
    },
  );
});

test("a completed desktop install does not overwrite its state", async () => {
  const calls: string[] = [];
  await withBridge(
    {
      getOnboardingStatus: async () => {
        calls.push("get");
        return DESKTOP_ONBOARDING_COMPLETE_VALUE;
      },
    },
    async () => {
      const status = await ensureDesktopOnboardingStatus();
      assert.equal(status, DESKTOP_ONBOARDING_COMPLETE_VALUE);
      assert.deepEqual(calls, ["get"]);
    },
  );
});

test("completion writes the durable desktop state", async () => {
  const calls: string[] = [];
  await withBridge(
    {
      setOnboardingStatus: async (status: string) => {
        calls.push(`set:${status}`);
      },
    },
    async () => {
      await markDesktopOnboardingComplete();
      assert.deepEqual(calls, [`set:${DESKTOP_ONBOARDING_COMPLETE_VALUE}`]);
    },
  );
});

test("no bridge (browser) falls back to pending without writing", async () => {
  await withBridge(null, async () => {
    const status = await ensureDesktopOnboardingStatus();
    assert.equal(status, DESKTOP_ONBOARDING_PENDING_VALUE);
  });
});

test("the app stays hidden when the completion marker cannot be saved", async () => {
  let appShown = false;
  await withBridge(
    {
      setOnboardingStatus: async () => {
        throw new Error("state directory is read-only");
      },
    },
    async () => {
      await assert.rejects(
        completeDesktopOnboarding({
          desktopRuntime: true,
          previewRequested: false,
          showApp: () => {
            appShown = true;
          },
        }),
        /state directory is read-only/,
      );
    },
  );
  assert.equal(appShown, false);
});

test("the app appears only after the completion marker is saved", async () => {
  const events: string[] = [];
  await withBridge(
    {
      setOnboardingStatus: async () => {
        events.push("save-complete");
      },
    },
    async () => {
      await completeDesktopOnboarding({
        desktopRuntime: true,
        previewRequested: false,
        showApp: () => events.push("show-app"),
      });
    },
  );
  assert.deepEqual(events, ["save-complete", "show-app"]);
});
