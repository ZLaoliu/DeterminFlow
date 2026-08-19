/**
 * 章节视图：章节目录 + 章节详情（章纲/正文阅读/伏笔/导出/编辑）+ 管线生成。
 */
import { useCallback, useEffect, useState } from "react";
import { BookOpen, Download, FilePlus2, Loader2, PenLine, Plus, Trash2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/use-toast";
import {
  ChapterDetail, ChapterMeta, listChapters, fetchChapter, updateChapter,
  deleteChapter, createChapter, exportChapter,
} from "@/lib/booksApi";
import { PipelineRunner } from "./PipelineRunner";
import { RevisionButton } from "./RevisionButton";

interface Props {
  bookId: string;
  onRunningChange?: (running: boolean) => void;
}

const REVISION_PREVIEW_LIMIT = 12_000;

function revisionPreview(content: string) {
  if (content.length <= REVISION_PREVIEW_LIMIT) return content;
  return `${content.slice(0, REVISION_PREVIEW_LIMIT)}\n\n（目标章节正文较长，此处仅附带前 ${REVISION_PREVIEW_LIMIT} 字作为定位摘要；完整正文由工作流从文件读取。）`;
}

export function ChaptersView({ bookId, onRunningChange }: Props) {
  const [chapters, setChapters] = useState<ChapterMeta[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ChapterDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState({ title: "", status: "", outline: "", body: "", foreshadowing: "" });
  const [showNew, setShowNew] = useState(false);
  const [newForm, setNewForm] = useState({ title: "", number: "" });
  const [saving, setSaving] = useState(false);
  const { toast } = useToast();

  const load = useCallback(async () => {
    try {
      setChapters(await listChapters(bookId));
    } finally {
      setLoading(false);
    }
  }, [bookId]);

  useEffect(() => { load(); }, [load]);

  const select = async (id: string) => {
    setSelectedId(id);
    setEditing(false);
    setDetail(await fetchChapter(bookId, id));
  };

  const startEdit = () => {
    if (!detail) return;
    setForm({
      title: detail.title, status: detail.status,
      outline: detail.outline, body: detail.body, foreshadowing: detail.foreshadowing,
    });
    setEditing(true);
  };

  const save = async () => {
    if (!detail) return;
    setSaving(true);
    try {
      await updateChapter(bookId, detail.id, form);
      setEditing(false);
      toast({ title: "已保存", description: "章节已更新" });
      await select(detail.id);
      await load();
    } finally {
      setSaving(false);
    }
  };

  const remove = async (c: ChapterMeta) => {
    await deleteChapter(bookId, c.id);
    if (selectedId === c.id) { setSelectedId(null); setDetail(null); }
    toast({ title: "已删除" });
    await load();
  };

  const exportMd = async () => {
    if (!detail) return;
    const { content } = await exportChapter(bookId, detail.id);
    const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `第${detail.number}章_${detail.title}.md`;
    a.click();
    URL.revokeObjectURL(url);
    toast({ title: "已导出", description: `第${detail.number}章 ${detail.title}.md` });
  };

  const createNew = async () => {
    setSaving(true);
    try {
      const number = newForm.number ? Number(newForm.number) : undefined;
      await createChapter(bookId, { title: newForm.title, number });
      setShowNew(false);
      setNewForm({ title: "", number: "" });
      toast({ title: "已创建章节" });
      await load();
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <div className="flex justify-center py-16"><Loader2 className="w-6 h-6 animate-spin text-muted-foreground" /></div>;

  return (
    <div className="space-y-4">
      <PipelineRunner
        bookId={bookId}
        stage="chapters"
        stageLabel="章节"
        placeholder="例如：第 1 章关键事件；本章要埋的伏笔；字数要求……"
        onDone={async () => { await load(); if (selectedId) await select(selectedId); }}
        onRunningChange={onRunningChange} hasData={chapters.length > 0}
      />
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-3">
        <PipelineRunner
          bookId={bookId}
          stage="polish"
          stageLabel="章节润色"
          placeholder="对最新章节进行去 AI 味和连载质量润色……"
          onDone={async () => { await load(); if (selectedId) await select(selectedId); }}
          onRunningChange={onRunningChange}
          hasData={chapters.length > 0}
          alwaysRunStage
        />
        <PipelineRunner
          bookId={bookId}
          stage="post_hoc"
          stageLabel="章节后验"
          placeholder="在正文定稿后进行事实核对、伏笔回收和状态更新；润色后需要重新执行……"
          onDone={async () => { await load(); if (selectedId) await select(selectedId); }}
          onRunningChange={onRunningChange}
          hasData={chapters.length > 0}
          alwaysRunStage
        />
      </div>

      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <CardTitle className="text-sm">章节目录</CardTitle>
          <Badge variant="secondary" className="text-xs">{chapters.length}</Badge>
        </div>
        <Button type="button" size="sm" variant="outline" onClick={() => setShowNew(true)}>
          <Plus className="w-4 h-4 mr-1" />新建章节
        </Button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 items-start">
        {/* 目录 */}
        <Card className="lg:col-span-1">
          <CardContent className="p-2 max-h-[560px] overflow-y-auto">
            {chapters.length === 0 ? (
              <p className="text-sm text-muted-foreground text-center py-8">还没有章节，用上方卡片生成或新建</p>
            ) : (
              chapters.map((c) => (
                <div key={c.id}>
                  <button
                    type="button"
                    onClick={() => select(c.id)}
                    className={`w-full flex items-center justify-between gap-2 px-3 py-2 rounded-lg text-sm transition-colors ${selectedId === c.id ? "bg-primary/10 text-primary" : "hover:bg-accent"}`}
                  >
                    <span className="flex items-center gap-2 min-w-0">
                      <BookOpen size={14} className="shrink-0 text-muted-foreground" aria-hidden="true" />
                      <span className="truncate">第{c.number}章 · {c.title}</span>
                    </span>
                    <span className="flex items-center gap-1 shrink-0">
                      {c.status && c.status !== "草稿" && <Badge variant="outline" className="text-[10px]">{c.status}</Badge>}
                      <button type="button" aria-label={`删除第${c.number}章`} onClick={(e) => { e.stopPropagation(); remove(c); }} className="p-1 text-muted-foreground hover:text-red-400">
                        <Trash2 size={12} />
                      </button>
                    </span>
                  </button>
                </div>
              ))
            )}
          </CardContent>
        </Card>

        {/* 详情 */}
        <Card className="lg:col-span-2">
          <CardHeader className="pb-2">
            <div className="flex items-start justify-between gap-2">
              <CardTitle className="text-sm">
                {detail ? `第${detail.number}章 · ${detail.title}` : "选择章节查看详情"}
              </CardTitle>
              {detail && !editing && (
                <div className="flex gap-2 shrink-0">
                  <Button type="button" size="sm" variant="outline" onClick={startEdit}>
                    <PenLine className="w-3.5 h-3.5 mr-1" />编辑
                  </Button>
                  <Button type="button" size="sm" variant="outline" onClick={exportMd}>
                    <Download className="w-3.5 h-3.5 mr-1" />导出
                  </Button>
                </div>
              )}
              {detail && editing && (
                <div className="flex gap-2 shrink-0">
                  <Button type="button" size="sm" variant="outline" onClick={() => setEditing(false)}>
                    <X className="w-3.5 h-3.5 mr-1" />取消
                  </Button>
                  <Button type="button" size="sm" onClick={save} disabled={saving}>
                    {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin mr-1" /> : null}保存
                  </Button>
                </div>
              )}
            </div>
          </CardHeader>
          <CardContent>
            {!detail ? (
              <p className="text-sm text-muted-foreground text-center py-12">从左侧选择章节</p>
            ) : editing ? (
              <div className="space-y-3">
                <div className="grid grid-cols-2 gap-3">
                  <div className="space-y-1">
                    <Label>标题</Label>
                    <Input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
                  </div>
                  <div className="space-y-1">
                    <Label>状态</Label>
                    <Input value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })} placeholder="草稿 / 已写 / 待写" />
                  </div>
                </div>
                <div className="space-y-1">
                  <Label>章纲（情节摘要）</Label>
                  <Textarea rows={3} value={form.outline} onChange={(e) => setForm({ ...form, outline: e.target.value })} />
                </div>
                <div className="space-y-1">
                  <Label>正文</Label>
                  <Textarea rows={12} className="font-serif" value={form.body} onChange={(e) => setForm({ ...form, body: e.target.value })} />
                </div>
                <div className="space-y-1">
                  <Label>伏笔</Label>
                  <Textarea rows={3} value={form.foreshadowing} onChange={(e) => setForm({ ...form, foreshadowing: e.target.value })} />
                </div>
              </div>
            ) : (
              <div className="space-y-4">
                <Card className="cursor-pointer transition-colors hover:border-primary/50" onClick={startEdit} role="button" aria-label="编辑章纲">
                  <div className="p-3 text-sm">
                    <div className="mb-2 flex items-center justify-between gap-2">
                      <div className="text-xs font-medium text-primary">章纲</div>
                      <RevisionButton
                        bookId={bookId}
                        stage="chapters"
                        onDone={async () => { await select(detail.id); await load(); }}
                        onRunningChange={onRunningChange}
                        target={{
                          source_id: detail.id,
                          logical_role: "chapter_outline",
                          section_path: [String(detail.number), "章纲"],
                          title: `第${detail.number}章章纲`,
                          content: detail.outline || "",
                        }}
                      />
                    </div>
                    <div className="whitespace-pre-wrap leading-relaxed text-slate-300">{detail.outline || "（未填写）"}</div>
                  </div>
                </Card>
                <Card className="cursor-pointer transition-colors hover:border-primary/50" onClick={startEdit} role="button" aria-label="编辑正文">
                  <div className="p-3 text-sm">
                    <div className="mb-2 flex items-center justify-between gap-2">
                      <div className="text-xs font-medium text-primary">正文</div>
                      <RevisionButton
                        bookId={bookId}
                        stage="chapters"
                        onDone={async () => { await select(detail.id); await load(); }}
                        onRunningChange={onRunningChange}
                        target={{
                          source_id: detail.id,
                          logical_role: "chapter_body",
                          section_path: [String(detail.number), "正文"],
                          title: `第${detail.number}章正文`,
                          content: revisionPreview(detail.body || ""),
                        }}
                      />
                    </div>
                    <div className="max-h-[420px] overflow-y-auto whitespace-pre-wrap font-serif leading-relaxed text-slate-300">
                      {detail.body || "（暂无正文）"}
                    </div>
                  </div>
                </Card>
                <Card className="cursor-pointer border-amber-500/20 bg-amber-500/5 transition-colors hover:border-amber-500/50" onClick={startEdit} role="button" aria-label="编辑伏笔">
                  <div className="p-3 text-sm">
                    <div className="mb-2 flex items-center justify-between gap-2">
                      <div className="text-xs font-medium text-amber-500">伏笔与章末资产</div>
                      <RevisionButton
                        bookId={bookId}
                        stage="chapters"
                        onDone={async () => { await select(detail.id); await load(); }}
                        onRunningChange={onRunningChange}
                        target={{
                          source_id: detail.id,
                          logical_role: "chapter_foreshadowing",
                          section_path: [String(detail.number), "伏笔与章末资产"],
                          title: `第${detail.number}章伏笔与章末资产`,
                          content: detail.foreshadowing || "",
                        }}
                      />
                    </div>
                    <div className="whitespace-pre-wrap leading-relaxed text-slate-300">{detail.foreshadowing || "（未填写）"}</div>
                  </div>
                </Card>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {showNew && (
        <Dialog open onOpenChange={(open) => !open && setShowNew(false)}>
          <DialogContent>
            <DialogHeader><DialogTitle>新建章节</DialogTitle></DialogHeader>
            <div className="space-y-3">
              <div className="space-y-1">
                <Label>章节名</Label>
                <Input value={newForm.title} onChange={(e) => setNewForm({ ...newForm, title: e.target.value })} placeholder="如：醒来" />
              </div>
              <div className="space-y-1">
                <Label>章节号（留空自动）</Label>
                <Input value={newForm.number} onChange={(e) => setNewForm({ ...newForm, number: e.target.value })} placeholder="如：1" />
              </div>
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setShowNew(false)}>取消</Button>
              <Button type="button" onClick={createNew} disabled={saving || !newForm.title.trim()}>
                {saving ? <Loader2 className="w-4 h-4 animate-spin mr-1" /> : <FilePlus2 className="w-4 h-4 mr-1" />}创建
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </div>
  );
}
