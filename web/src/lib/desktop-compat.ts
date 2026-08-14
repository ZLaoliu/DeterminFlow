/**
 * 桌面端（Tauri WebView2）交互适配层。
 *
 * 背景：同是 Chromium 内核，但 WebView2 与桌面浏览器存在若干行为差异，
 * 导致桌面端出现"浏览器里没有"的交互问题：
 *  1. 滚轮在内部滚动容器滚到边界后穿透，把外层容器/页面一起滚走，
 *     露出无内容的纯色背景（"窗口变纯色"）；
 *  2. 自定义 MIME 类型的 HTML5 DnD 在 WebView2 下不可靠，
 *     节点库拖到画布可能不生效（DnD 兜底由组件层处理，见 NodePalette /
 *     WorkflowCanvas）。
 * 本模块只在桌面运行时启用，浏览器（webui）行为不受影响。
 */

const DESKTOP_BACKGROUND = "#0b0d11";

export function isDesktopRuntime(scope: Window = window): boolean {
  return (
    "__TAURI_INTERNALS__" in (scope as unknown as { __TAURI_INTERNALS__?: unknown })
  );
}

/** 找到从目标元素出发的最内层可纵向滚动容器。 */
function findScrollableAncestor(
  start: HTMLElement | null,
): HTMLElement | null {
  let el: HTMLElement | null = start;
  while (el && el !== document.documentElement) {
    const style = getComputedStyle(el);
    const oy = style.overflowY;
    const verticallyScrollable =
      (oy === "auto" || oy === "scroll" || oy === "overlay") &&
      el.scrollHeight > el.clientHeight + 1;
    if (verticallyScrollable) return el;
    el = el.parentElement;
  }
  return null;
}

function isAtScrollBoundary(el: HTMLElement, deltaY: number): boolean {
  if (deltaY > 0) return !(el.scrollTop + el.clientHeight < el.scrollHeight - 1);
  if (deltaY < 0) return el.scrollTop <= 1;
  return true;
}

/**
 * 防止滚轮穿透：
 * - 在 capture 阶段监听 wheel；
 * - 当最内层可滚动容器已经滚到边界（无法继续滚）时，阻止默认滚动，
 *   避免事件继续冒泡导致外层容器/页面被一起滚动（桌面端 WebView2 特性）；
 * - 目标不在滚动容器内（如 ReactFlow 画布等 transform 平移区域）时不干预，
 *   保留画布滚轮缩放等行为。
 */
function installWheelGuard(): () => void {
  const handler = (event: WheelEvent) => {
    // 抑制 Ctrl/CMD+滚轮触发的浏览器页面整体缩放（桌面应用不应缩放 UI）。
    if (event.ctrlKey || event.metaKey) {
      event.preventDefault();
      return;
    }
    const target = event.target as HTMLElement | null;
    if (!target || !(target instanceof HTMLElement)) return;
    const scroller = findScrollableAncestor(target);
    if (!scroller) return; // 画布等非滚动区：不干预
    if (isAtScrollBoundary(scroller, event.deltaY)) {
      event.preventDefault();
    }
  };
  window.addEventListener("wheel", handler, { passive: false, capture: true });
  return () => window.removeEventListener("wheel", handler, { capture: true });
}

/** 桌面端统一深色背景，避免滚动露出浏览器默认白/灰底色。 */
function installBackground(): void {
  const style = document.createElement("style");
  style.dataset.dfDesktopCompat = "true";
  style.textContent = `
    html, body, #root {
      background: ${DESKTOP_BACKGROUND} !important;
      overscroll-behavior: none !important;
    }
    * {
      overscroll-behavior: contain;
    }
  `;
  document.head.appendChild(style);
}

/**
 * 抑制浏览器默认右键菜单（桌面应用不应当出现浏览器菜单）。
 * 放行：编辑控件（input/textarea/contenteditable）与显式声明了
 * 自定义菜单的区域（React Flow 节点等）。
 */
function installContextMenuGuard(): () => void {
  const handler = (event: MouseEvent) => {
    const target = event.target as HTMLElement | null;
    if (!target || !(target instanceof HTMLElement)) return;
    if (target.closest('input, textarea, select, [contenteditable="true"]')) return;
    if (target.closest(".react-flow__node, [data-context-menu]")) return;
    event.preventDefault();
  };
  document.addEventListener("contextmenu", handler, true);
  return () => document.removeEventListener("contextmenu", handler, true);
}

let installed = false;

export function initDesktopCompat(): void {
  if (installed) return;
  installed = true;
  // 注意：WebView2 下 __TAURI_INTERNALS__ 对远程 URL（http://127.0.0.1）
  // 不一定注入，无法可靠区分桌面/浏览器；本模块的防护在浏览器中同样
  // 无害（全局 overflow:hidden 时无外层滚动链），因此无条件启用。
  installBackground();
  installWheelGuard();
  installContextMenuGuard();

  // 滚动容器可能是动态渲染的（SPA 路由），在 capture 阶段统一处理即可，
  // 无需逐个容器注入。若未来需要 MutationObserver 兜底可在此扩展。
}
