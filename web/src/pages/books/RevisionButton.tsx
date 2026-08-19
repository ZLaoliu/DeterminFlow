import { useCallback, useEffect, useRef, useState } from "react";
import { AlertCircle, Loader2, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { fetchPipelineStatus, RevisionTarget, runBookRevision } from "@/lib/booksApi";

interface Props {
  bookId: string;
  stage: string;
  target: RevisionTarget;
  onDone: () => void;
  onRunningChange?: (running: boolean) => void;
}

export function RevisionButton({ bookId, stage, target, onDone, onRunningChange }: Props) {
  const [open, setOpen] = useState(false);
  const [request, setRequest] = useState("");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const stopPolling = useCallback(() => {
    if (timerRef.current) clearInterval(timerRef.current);
    timerRef.current = null;
  }, []);

  useEffect(() => () => stopPolling(), [stopPolling]);

  const poll = useCallback(() => {
    timerRef.current = setInterval(async () => {
      try {
        const status = await fetchPipelineStatus(bookId);
        if (!status.running && status.status !== "running") {
          stopPolling();
          setRunning(false);
          onRunningChange?.(false);
          if (status.status === "error") {
            setError(status.error || "抽卡修改失败");
          } else {
            setOpen(false);
            setRequest("");
            onDone();
          }
        }
      } catch {
        // 临时轮询失败时保留任务状态，下次继续查询。
      }
    }, 2000);
  }, [bookId, onDone, onRunningChange, stopPolling]);

  const submit = async () => {
    if (running || !request.trim()) return;
    setRunning(true);
    onRunningChange?.(true);
    setError("");
    try {
      const result = await runBookRevision(bookId, {
        mode: "card",
        stage,
        user_request: request.trim(),
        target,
      });
      if (!result.started) {
        setError("当前已有任务在运行，请稍候");
        setRunning(false);
        onRunningChange?.(false);
        return;
      }
      poll();
    } catch (cause) {
      setError(String(cause));
      setRunning(false);
      onRunningChange?.(false);
    }
  };

  return <>
    <Button
      type="button"
      size="sm"
      variant="ghost"
      className="h-7 px-2 text-xs text-muted-foreground hover:text-primary"
      title="抽卡修改"
      aria-label={`抽卡修改 ${target.title}`}
      onClick={(event) => { event.stopPropagation(); setError(""); setOpen(true); }}
    >
      <Sparkles className="mr-1 h-3.5 w-3.5" aria-hidden="true" />抽卡
    </Button>
    <Dialog open={open} onOpenChange={(next) => { if (!running) setOpen(next); }}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>抽卡修改 · {target.title}</DialogTitle>
          <p className="text-sm text-muted-foreground">输入希望这张卡片呈现的方向。系统会只重做相关内容，并同步检查受影响的资料。</p>
        </DialogHeader>
        <div className="space-y-3">
          <div className="max-h-36 overflow-y-auto rounded border border-border/50 bg-muted/20 p-3 text-xs whitespace-pre-wrap text-muted-foreground">
            {target.content || "（当前为空）"}
          </div>
          <Textarea
            value={request}
            onChange={(event) => setRequest(event.target.value)}
            placeholder="例如：保留现有设定，但让代价更具体，并能在前三章实际触发。"
            rows={5}
            disabled={running}
            aria-label="抽卡修改意见"
          />
          {error && <div className="flex items-start gap-1.5 text-xs text-red-400"><AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />{error}</div>}
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" disabled={running} onClick={() => setOpen(false)}>取消</Button>
          <Button type="button" disabled={running || !request.trim()} onClick={submit}>
            {running ? <Loader2 className="mr-1.5 h-4 w-4 animate-spin" /> : <Sparkles className="mr-1.5 h-4 w-4" />}
            {running ? "抽卡中…" : "确认抽卡"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </>;
}
