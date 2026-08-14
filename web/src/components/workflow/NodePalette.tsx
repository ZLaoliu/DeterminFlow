/**
 * NodePalette - 节点类型面板
 *
 * 从后端 API 动态加载已注册的节点类型（Agent / 审批 / ...），
 * 参照 bk-sops 插件设计哲学，节点类型与编排引擎解耦。
 *
 * 拖拽说明：使用 Pointer Events 实现节点拖拽（替代 HTML5 DnD——
 * WebView2 下原生 DnD 不可靠）。按下节点卡片 → 拖动 → 松手时若光标
 * 落在画布（[data-df-canvas]）上，派发 window 级 "df-node-drop" 事件，
 * 由 WorkflowCanvas 接收并放置节点。键盘 Enter/Space 直接放置到画布中心。
 */
import { useEffect, useRef, useState } from "react";
import type { KeyboardEvent, PointerEvent } from "react";
import { Bot, CheckSquare, User, HelpCircle } from "lucide-react";
import { fetchNodeTypes } from "../../lib/api";
import { NodeTypeOption, NODE_TYPE_COLORS } from "../../types";

const NODE_DRAG_PREFIX = "application/workflow-node:";

/** 在画布上放置节点的统一事件（指针拖拽与键盘共用）。 */
function dispatchNodeDrop(nodeType: string, clientX: number, clientY: number) {
  window.dispatchEvent(
    new CustomEvent("df-node-drop", {
      detail: { nodeType, clientX, clientY },
    }),
  );
}

/** 键盘触发：Enter/Space 把节点放到画布中心（替代模拟 dragstart）。 */
const handleDragKeyDown = (e: KeyboardEvent, nodeType: string) => {
  if (e.key !== "Enter" && e.key !== " ") return;
  e.preventDefault();
  const canvas = document.querySelector<HTMLElement>("[data-df-canvas]");
  if (!canvas) return;
  const rect = canvas.getBoundingClientRect();
  dispatchNodeDrop(
    nodeType,
    rect.left + rect.width / 2,
    rect.top + rect.height / 2,
  );
};

const ICON_MAP: Record<string, React.ReactNode> = {
  bot: <Bot size={14} />,
  "check-square": <CheckSquare size={14} />,
  user: <User size={14} />,
};

export default function NodePalette() {
  const [nodeTypes, setNodeTypes] = useState<NodeTypeOption[]>([]);
  const [loading, setLoading] = useState(true);
  const dragRef = useRef<{ nodeType: string } | null>(null);

  /** 指针拖拽开始：左键按下记录类型并捕获指针。 */
  const handlePointerDown = (e: PointerEvent<HTMLDivElement>, nodeType: string) => {
    if (e.button !== 0) return;
    e.preventDefault();
    dragRef.current = { nodeType };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };

  /** 指针拖拽结束：光标落在画布上则派发放置事件。 */
  const handlePointerUp = (e: PointerEvent<HTMLDivElement>) => {
    if (!dragRef.current) return;
    const { nodeType } = dragRef.current;
    dragRef.current = null;
    const el = document.elementFromPoint(e.clientX, e.clientY);
    if (!el) return;
    let target: HTMLElement | null = el as HTMLElement;
    while (target && target !== document.body) {
      if (target.hasAttribute?.("data-df-canvas")) {
        dispatchNodeDrop(nodeType, e.clientX, e.clientY);
        return;
      }
      target = target.parentElement;
    }
  };

  useEffect(() => {
    fetchNodeTypes()
      .then((types) => setNodeTypes(types))
      .catch(() => {
        // fallback: 至少显示 Agent 节点
        setNodeTypes([
          {
            node_type: "agent",
            label: "Agent 节点",
            icon: "bot",
            params_schema: [],
          },
        ]);
      })
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <div className="w-52 h-full bg-slate-900 border-r border-indigo-500/10 flex items-center justify-center" role="status" aria-label="加载节点类型">
        <div className="w-4 h-4 border-2 border-indigo-500/30 border-t-indigo-500 rounded-full animate-spin motion-reduce:animate-none" aria-hidden="true" />
        <span className="sr-only">加载中...</span>
      </div>
    );
  }

  return (
    <div className="w-52 h-full bg-slate-900 border-r border-indigo-500/10 flex flex-col shrink-0 select-none" role="complementary" aria-label="节点类型面板">
      {/* Header */}
      <div className="p-4 border-b border-indigo-500/10">
        <h3 className="text-xs font-semibold text-slate-400">
          节点库
        </h3>
        <p className="text-xs text-slate-500 mt-0.5">拖拽到画布添加节点</p>
      </div>

      {/* Node cards */}
      <div className="flex-1 overflow-y-auto p-3 space-y-2" role="list" aria-label="节点类型列表">
        {nodeTypes.map((nt) => {
          const color =
            NODE_TYPE_COLORS[nt.node_type] || "#6366F1"; // indigo-500 fallback
          const iconNode = ICON_MAP[nt.icon] || <HelpCircle size={14} />;

          return (
            <div key={nt.node_type} className="space-y-0.5" role="listitem">
              <div
                onPointerDown={(e) => handlePointerDown(e, nt.node_type)}
                onPointerUp={handlePointerUp}
                className="group flex items-start gap-2.5 p-2.5 rounded-lg bg-slate-950 border border-indigo-500/10 hover:border-indigo-500/40 cursor-grab active:cursor-grabbing transition-all duration-200 hover:shadow-md hover:shadow-indigo-500/5 hover:translate-x-0.5"
                role="button"
                aria-label={`拖拽添加 ${nt.label}`}
                tabIndex={0}
                onKeyDown={(e) => handleDragKeyDown(e, nt.node_type)}
              >
                <div
                  className="w-6 h-6 rounded shrink-0 flex items-center justify-center text-white"
                  style={{ backgroundColor: color }}
                  aria-hidden="true"
                >
                  {iconNode}
                </div>
                <div className="min-w-0">
                  <div className="text-xs font-medium text-slate-100 truncate">
                    {nt.label}
                  </div>
                  <div className="text-xs text-slate-500 mt-0.5">
                    {nt.node_type === "agent"
                      ? "AI Agent 处理节点"
                      : nt.node_type === "approval"
                        ? "人工审批决策节点"
                        : nt.node_type}
                  </div>
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {/* Gateway section */}
      <div className="px-3 py-2 border-t border-indigo-500/10">
        <h3 className="text-xs font-semibold text-slate-400 mb-2">
          流程控制
        </h3>
        <div className="space-y-2" role="list" aria-label="流程控制节点">
          <div
            onPointerDown={(e) => handlePointerDown(e, "parallel_gateway")}
            onPointerUp={handlePointerUp}
            className="group flex items-center gap-2 p-2 rounded-lg bg-slate-950 border border-purple-500/10 hover:border-purple-500/40 cursor-grab active:cursor-grabbing transition-all duration-200 hover:shadow-md"
            role="listitem"
            aria-label="拖拽添加并行网关"
            tabIndex={0}
            onKeyDown={(e) => handleDragKeyDown(e, "converge_gateway")}
          >
            <div className="w-5 h-5 rotate-45 rounded border-2 border-purple-500 flex items-center justify-center text-xs font-bold text-purple-500" aria-hidden="true">
              <span className="-rotate-45">∥</span>
            </div>
            <div>
              <div className="text-xs font-medium text-slate-100">并行网关</div>
              <div className="text-xs text-slate-500">多分支并行执行</div>
            </div>
          </div>
          <div
            onPointerDown={(e) => handlePointerDown(e, "converge_gateway")}
            onPointerUp={handlePointerUp}
            className="group flex items-center gap-2 p-2 rounded-lg bg-slate-950 border border-amber-500/10 hover:border-amber-500/40 cursor-grab active:cursor-grabbing transition-all duration-200 hover:shadow-md"
            role="listitem"
            aria-label="拖拽添加汇聚网关"
            tabIndex={0}
            onKeyDown={(e) => handleDragKeyDown(e, "condition_gateway")}
          >
            <div className="w-5 h-5 rotate-45 rounded border-2 border-amber-500 flex items-center justify-center text-xs font-bold text-amber-500" aria-hidden="true">
              <span className="-rotate-45">⋈</span>
            </div>
            <div>
              <div className="text-xs font-medium text-slate-100">汇聚网关</div>
              <div className="text-xs text-slate-500">等待全部完成后汇聚</div>
            </div>
          </div>
          <div
            onPointerDown={(e) => handlePointerDown(e, "condition_gateway")}
            onPointerUp={handlePointerUp}
            className="group flex items-center gap-2 p-2 rounded-lg bg-slate-950 border border-blue-500/10 hover:border-blue-500/40 cursor-grab active:cursor-grabbing transition-all duration-200 hover:shadow-md"
            role="listitem"
            aria-label="拖拽添加条件网关"
            tabIndex={0}
            onKeyDown={(e) => handleDragKeyDown(e, "parallel_gateway")}
          >
            <div className="w-5 h-5 rotate-45 rounded border-2 border-blue-500 flex items-center justify-center text-xs font-bold text-blue-500" aria-hidden="true">
              <span className="-rotate-45">?</span>
            </div>
            <div>
              <div className="text-xs font-medium text-slate-100">条件网关</div>
              <div className="text-xs text-slate-500">分支/循环条件判断</div>
            </div>
          </div>
          <div
            onPointerDown={(e) => handlePointerDown(e, "loop_gateway")}
            onPointerUp={handlePointerUp}
            className="group flex items-center gap-2 p-2 rounded-lg bg-slate-950 border border-emerald-500/10 hover:border-emerald-500/40 cursor-grab active:cursor-grabbing transition-all duration-200 hover:shadow-md"
            role="listitem"
            aria-label="拖拽添加循环网关"
            tabIndex={0}
            onKeyDown={(e) => handleDragKeyDown(e, "loop_gateway")}
          >
            <div className="w-5 h-5 rotate-45 rounded border-2 border-emerald-500 flex items-center justify-center text-xs font-bold text-emerald-500" aria-hidden="true">
              <span className="-rotate-45">↻</span>
            </div>
            <div>
              <div className="text-xs font-medium text-slate-100">循环网关</div>
              <div className="text-xs text-slate-500">列表遍历/次数循环</div>
            </div>
          </div>
        </div>
      </div>

      {/* Footer: START/END info */}
      <div className="p-3 border-t border-indigo-500/10">
        <p className="text-xs text-slate-500 mb-2">
          START / END 自动管理
        </p>
        <div className="space-y-1.5" role="list" aria-label="自动管理节点">
          <div className="flex items-center gap-2 px-2 py-1.5 rounded-md bg-slate-950/50" role="listitem">
            <div className="w-1.5 h-1.5 rounded-full bg-green-500" aria-hidden="true" />
            <span className="text-xs text-slate-400">START — 入口</span>
          </div>
          <div className="flex items-center gap-2 px-2 py-1.5 rounded-md bg-slate-950/50" role="listitem">
            <div className="w-1.5 h-1.5 rounded-full bg-red-500" aria-hidden="true" />
            <span className="text-xs text-slate-400">END — 出口</span>
          </div>
        </div>
      </div>
    </div>
  );
}
