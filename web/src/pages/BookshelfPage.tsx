/**
 * 书架页：封面卡片网格（无封面 = 白底黑字书名）+ 新建书 + 书详情容器。
 */
import { useCallback, useEffect, useState } from "react";
import { Loader2, Plus, Trash2, LibraryBig, User, Globe2, BookOpen, Sparkles, RotateCcw, Archive } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { useToast } from "@/components/ui/use-toast";
import {
  Book, DeletedBook, createBook, deleteBook, listBooks, listDeletedBooks, restoreDeletedBook, permanentlyDeleteBook,
  scanWorkspaces, importFromWorkspace,
} from "@/lib/booksApi";
import { BookDetailPage } from "./BookDetailPage";

const TAG_SUGGESTIONS = ["玄幻", "仙侠", "科幻", "都市", "历史", "爽文", "系统流", "凡人流", "升级流", "多女主", "轻松", "黑暗风"];

export default function BookshelfPage() {
  const [books, setBooks] = useState<Book[]>([]);
  const [loading, setLoading] = useState(true);
  const [showCreate, setShowCreate] = useState(false);
  const [selectedBook, setSelectedBook] = useState<Book | null>(null);
  const [form, setForm] = useState({ title: "", description: "", tags: [] as string[] });
  const [tagInput, setTagInput] = useState("");
  const [creating, setCreating] = useState(false);
  const [showTrash, setShowTrash] = useState(false);
  const [trash, setTrash] = useState<DeletedBook[]>([]);
  const [trashLoading, setTrashLoading] = useState(false);
  // 创建向导（新建书后弹出，按管线阶段补完关键内容）
  const [scanCandidates, setScanCandidates] = useState<{ source: string; title: string }[]>([]);
  const { toast } = useToast();

  const load = useCallback(async () => {
    try {
      setBooks(await listBooks());
    } finally {
      setLoading(false);
    }
  }, []);

  // 自动识别：扫描工作区，找出尚未导入书籍的会话数据
  useEffect(() => {
    (async () => {
      try {
        const candidates = await scanWorkspaces();
        if (!candidates.length) return;
        const existing = await listBooks();
        const titles = new Set(existing.map((b) => b.title));
        const pending = candidates.filter((c) => !titles.has(c.title));
        setScanCandidates(pending);
      } catch { /* 扫描失败静默 */ }
    })();
  }, []);

  useEffect(() => { load(); }, [load]);

  const toggleTag = (tag: string) => {
    setForm((f) => ({
      ...f,
      tags: f.tags.includes(tag) ? f.tags.filter((t) => t !== tag) : [...f.tags, tag],
    }));
  };

  const addTag = () => {
    const t = tagInput.trim();
    if (t && !form.tags.includes(t)) {
      setForm((f) => ({ ...f, tags: [...f.tags, t] }));
    }
    setTagInput("");
  };

  const create = async () => {
    if (!form.title.trim()) return;
    setCreating(true);
    try {
      const book = await createBook({
        title: form.title.trim(),
        description: form.description.trim(),
        tags: form.tags,
      });
      setShowCreate(false);
      setForm({ title: "", description: "", tags: [] });
      toast({ title: "已创建", description: `《${book.title}》已创建，创作会话已就绪` });
      await load();
      setSelectedBook(book);
    } finally {
      setCreating(false);
    }
  };

  const importCandidate = async (c: { source: string; title: string }) => {
    try {
      await importFromWorkspace(c.source, c.title);
      toast({ title: "已导入", description: `《${c.title}》已加入书架` });
      setScanCandidates((list) => list.filter((x) => x.source !== c.source));
      await load();
    } catch (e) {
      toast({ title: "导入失败", description: String(e), variant: "destructive" });
    }
  };

  const remove = async (b: Book) => {
    if (!window.confirm(`确定将《${b.title}》移入回收站吗？`)) return;
    await deleteBook(b.book_id);
    toast({ title: "已删除" });
    await load();
  };

  const openTrash = async () => {
    setShowTrash(true);
    setTrashLoading(true);
    try { setTrash(await listDeletedBooks()); } finally { setTrashLoading(false); }
  };

  const restore = async (item: DeletedBook) => {
    try {
      await restoreDeletedBook(item.id);
      toast({ title: "已恢复", description: `《${item.title}》已恢复到书架` });
      setTrash((items) => items.filter((current) => current.id !== item.id));
      await load();
    } catch (error) {
      toast({ title: "恢复失败", description: String(error), variant: "destructive" });
    }
  };

  const permanentlyDelete = async (item: DeletedBook) => {
    if (!window.confirm(`确定彻底删除《${item.title}》吗？此操作不可恢复。`)) return;
    try {
      await permanentlyDeleteBook(item.id);
      setTrash((items) => items.filter((current) => current.id !== item.id));
      toast({ title: "已彻底删除", description: `《${item.title}》的数据已删除` });
    } catch (error) {
      toast({ title: "删除失败", description: String(error), variant: "destructive" });
    }
  };

  if (selectedBook) {
    return (
      <BookDetailPage
        key={selectedBook.book_id}
        bookId={selectedBook.book_id}
        onBack={() => { setSelectedBook(null); load(); }}
        onBookChanged={load}
      />
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-lg font-semibold">书籍管理</h2>
          <p className="text-xs text-muted-foreground">你的创作书架 —— 世界观、角色、大纲、章节，一切尽收眼底</p>
        </div>
        <div className="flex items-center gap-2">
          <Button type="button" variant="outline" onClick={openTrash}>
            <Archive className="w-4 h-4 mr-1" />回收站
          </Button>
          <Button type="button" onClick={() => setShowCreate(true)}>
            <Plus className="w-4 h-4 mr-1" />新建书
          </Button>
        </div>
      </div>

      {scanCandidates.length > 0 && (
        <div className="p-3 rounded-lg border border-amber-500/30 bg-amber-500/5 text-sm space-y-2">
          <div className="text-amber-400 flex items-center gap-2">
            <Sparkles className="w-4 h-4" aria-hidden="true" />自动识别到未导入的书籍数据
          </div>
          <div className="flex flex-wrap gap-2">
            {scanCandidates.map((c) => (
              <button
                key={c.source}
                type="button"
                onClick={() => importCandidate(c)}
                className="flex items-center gap-2 px-3 py-1.5 rounded-full border border-border/40 hover:border-primary/60 transition-colors text-xs"
              >
                导入《{c.title}》
              </button>
            ))}
          </div>
        </div>
      )}

      {loading ? (
        <div className="flex justify-center py-16"><Loader2 className="w-6 h-6 animate-spin text-muted-foreground" /></div>
      ) : books.length === 0 ? (
        <div className="text-center py-20 space-y-3">
          <LibraryBig className="w-12 h-12 mx-auto text-muted-foreground/40" aria-hidden="true" />
          <p className="text-sm text-muted-foreground">书架空空如也 —— 点"新建书"，AI 会为你建一个专属创作会话</p>
        </div>
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-4">
          {books.map((b) => (
            <div key={b.book_id} className="group relative">
              <button
                type="button"
                onClick={() => setSelectedBook(b)}
                className="w-full rounded-lg border border-border/40 overflow-hidden bg-card hover:border-primary/50 hover:shadow-lg transition-all text-left"
              >
                {/* 封面 */}
                <div className="aspect-[3/4] bg-white flex items-center justify-center p-3 relative">
                  {b.cover ? (
                    <img src={b.cover} alt={b.title} className="w-full h-full object-cover" />
                  ) : (
                    <div className="text-center px-2">
                      <div className="text-slate-900 font-bold text-base sm:text-lg leading-snug break-words">{b.title}</div>
                    </div>
                  )}
                  {b.pipeline_status === "running" && (
                    <span className="absolute top-1.5 right-1.5 bg-primary/90 text-white text-[10px] px-1.5 py-0.5 rounded-full flex items-center gap-1">
                      <Loader2 className="w-2.5 h-2.5 animate-spin" aria-hidden="true" />生成中
                    </span>
                  )}
                </div>
                <div className="p-2 space-y-1">
                  <div className="text-xs font-medium text-slate-200 truncate">{b.title}</div>
                  <div className="text-[11px] text-muted-foreground flex items-center gap-2">
                    <span className="flex items-center gap-0.5"><Globe2 size={10} />{b.counts.worldview}</span>
                    <span className="flex items-center gap-0.5"><User size={10} />{b.counts.characters}</span>
                    <span className="flex items-center gap-0.5"><BookOpen size={10} />{b.counts.chapters}</span>
                  </div>
                </div>
              </button>
              <button
                type="button"
                aria-label={`删除 ${b.title}`}
                onClick={() => remove(b)}
                className="absolute top-1.5 left-1.5 p-1 rounded bg-black/50 text-red-300 opacity-0 group-hover:opacity-100 transition-opacity"
              >
                <Trash2 size={13} />
              </button>
            </div>
          ))}
        </div>
      )}

      {/* 新建书弹窗 */}
      {showCreate && (
        <Dialog open onOpenChange={(open) => !open && setShowCreate(false)}>
          <DialogContent>
            <DialogHeader><DialogTitle>新建书</DialogTitle></DialogHeader>
            <div className="space-y-3">
              <div className="space-y-1">
                <Label htmlFor="bk-title">书名 <span className="text-red-400">*</span></Label>
                <Input id="bk-title" autoFocus value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} placeholder="书名（将用于书架与创作会话）" />
              </div>
              <div className="space-y-1">
                <Label htmlFor="bk-desc">简介</Label>
                <Textarea id="bk-desc" rows={2} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} placeholder="一句话介绍这本书" />
              </div>
              <div className="space-y-1.5">
                <Label>标签定位（影响 AI 创作风格）</Label>
                <div className="flex flex-wrap gap-1.5">
                  {TAG_SUGGESTIONS.map((t) => (
                    <button
                      key={t}
                      type="button"
                      onClick={() => toggleTag(t)}
                      className={`text-xs px-2 py-1 rounded-full border transition-colors ${form.tags.includes(t) ? "border-primary bg-primary/15 text-primary" : "border-border/40 text-muted-foreground hover:border-primary/50"}`}
                    >
                      {t}
                    </button>
                  ))}
                </div>
                <div className="flex gap-2">
                  <Input value={tagInput} onChange={(e) => setTagInput(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addTag(); } }} placeholder="自定义标签" />
                  <Button type="button" variant="outline" size="sm" onClick={addTag}>添加</Button>
                </div>
                {form.tags.length > 0 && (
                  <div className="flex flex-wrap gap-1">
                    {form.tags.map((t) => <Badge key={t} className="text-[10px]">{t}</Badge>)}
                  </div>
                )}
              </div>
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setShowCreate(false)}>取消</Button>
              <Button type="button" onClick={create} disabled={creating || !form.title.trim()}>
                {creating ? <Loader2 className="w-4 h-4 animate-spin mr-1" /> : <Plus className="w-4 h-4 mr-1" />}创建
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}

      {showTrash && (
        <Dialog open onOpenChange={(open) => !open && setShowTrash(false)}>
          <DialogContent>
            <DialogHeader><DialogTitle>回收站</DialogTitle></DialogHeader>
            {trashLoading ? <div className="flex justify-center py-8"><Loader2 className="w-5 h-5 animate-spin" /></div> : trash.length === 0 ? <p className="py-8 text-center text-sm text-muted-foreground">回收站为空</p> : <div className="max-h-[55vh] space-y-2 overflow-y-auto">{trash.map((item) => <div key={item.id} className="flex items-center justify-between gap-3 rounded-md border border-border/40 p-3"><div className="min-w-0"><div className="truncate text-sm font-medium">{item.title}</div><div className="text-[11px] text-muted-foreground">删除时间：{item.deleted_at}</div></div><div className="flex shrink-0 items-center gap-1"><Button type="button" variant="outline" size="sm" onClick={() => restore(item)}><RotateCcw className="mr-1 h-3.5 w-3.5" />恢复</Button><Button type="button" variant="ghost" size="sm" className="text-red-400 hover:text-red-300" aria-label={`彻底删除 ${item.title}`} onClick={() => permanentlyDelete(item)}><Trash2 className="h-3.5 w-3.5" /></Button></div></div>)}</div>}
            <DialogFooter><Button type="button" variant="outline" onClick={() => setShowTrash(false)}>关闭</Button></DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </div>
  );
}
