/**
 * 管线修改卡：输入修改要求 → 后台执行 → 轮询状态 → 完成后刷新。
 * 用于已创建书籍的分类修改（世界观/角色/卷纲/近纲/章节）。
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Loader2, PencilLine, AlertCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { fetchPipelineStatus, runBookRevision, runPipelineStage } from "@/lib/booksApi";

interface Props {
  bookId: string;
  stage: string;
  stageLabel: string;
  placeholder: string;
  onDone: () => void;
  onRunningChange?: (running: boolean) => void;
  hasData?: boolean;   // 已有数据 → 修改模式；无数据 → 生成模式
  alwaysRunStage?: boolean;
}

export function PipelineRunner({
  bookId, stage, stageLabel, placeholder, onDone, onRunningChange, hasData, alwaysRunStage,
}: Props) {
  const isGenerate = !hasData || alwaysRunStage;
  const [input, setInput] = useState("");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const stopPolling = useCallback(() => {
    if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  useEffect(() => {
    onRunningChange?.(running);
    return () => stopPolling();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [running]);

  const poll = useCallback(() => {
    timerRef.current = setInterval(async () => {
      try {
        const status = await fetchPipelineStatus(bookId);
        if (!status.running && status.status !== "running") {
          stopPolling();
          setRunning(false);
          if (status.status === "error") {
            setError(status.error || "修改失败");
          }
          onDone();
        }
      } catch {
        // 轮询失败继续尝试
      }
    }, 2000);
  }, [bookId, onDone, stopPolling]);

  const handleRun = async () => {
    if (running || !input.trim()) return;
    setRunning(true);
    setError("");
    try {
      const result = isGenerate
        ? await runPipelineStage(bookId, stage, input.trim())
        : await runBookRevision(bookId, {
            mode: "batch",
            stage,
            user_request: input.trim(),
          });
      if (!result.started) {
        setError("当前已有任务在运行，请稍候");
        setRunning(false);
        return;
      }
      poll();
    } catch (e) {
      setError(String(e));
      setRunning(false);
    }
  };

  return (
    <Card className="border-dashed border-primary/30 bg-primary/5">
      <CardHeader className="pb-2">
        <CardTitle className="text-sm flex items-center gap-2">
          <PencilLine className="w-4 h-4 text-primary" aria-hidden="true" />
          {isGenerate ? `生成${stageLabel}` : `综合修改${stageLabel}`}
        </CardTitle>
        <CardDescription className="text-xs">
          {isGenerate
            ? `输入关键内容，AI 会在本书创作会话中按规范生成${stageLabel}（生成后可编辑）`
            : `可同时输入多条修改意见，系统会统一分析、更新相关内容并检查关联资料`}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <Textarea
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={placeholder}
          rows={2}
          disabled={running}
          aria-label={`${stageLabel}修改要求`}
        />
        <div className="flex items-center gap-3">
          <Button
            type="button"
            size="sm"
            onClick={handleRun}
            disabled={running || !input.trim()}
          >
            {running
              ? (<><Loader2 className="w-4 h-4 mr-2 animate-spin" aria-hidden="true" />{isGenerate ? "生成中…" : "修改中…"}</>)
              : (isGenerate ? "开始生成" : "提交综合修改")}
          </Button>
          {running && <span className="text-xs text-muted-foreground">正在本书创作会话中执行，完成后自动刷新…</span>}
          {error && (
            <span className="text-xs text-red-400 flex items-center gap-1">
              <AlertCircle className="w-3.5 h-3.5" aria-hidden="true" />{error}
            </span>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
