/**
 * 书详情页：侧边栏分类 + 内容视图 + 管线状态。
 */
import { useCallback, useEffect, useState } from "react";
import {
  ArrowLeft, BookOpen, Globe2, Loader2, MessagesSquare,
  Users, Trash2, CircleDot, AlertCircle, LibraryBig, FileCog,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { useToast } from "@/components/ui/use-toast";
import { Book, bindBookSession, deleteBook, fetchBook } from "@/lib/booksApi";
import { WorldviewView } from "./books/WorldviewView";
import { CharactersView } from "./books/CharactersView";
import { OutlineView } from "./books/OutlineView";
import { ChaptersView } from "./books/ChaptersView";
import { DocumentsView } from "./books/DocumentsView";

type Section = "worldview" | "characters" | "documents" | "outline" | "chapters";

const MENU: { key: Section; label: string; icon: typeof Globe2 }[] = [
  { key: "worldview", label: "世界观", icon: Globe2 },
  { key: "characters", label: "角色", icon: Users },
  { key: "documents", label: "故事宏观规则", icon: FileCog },
  { key: "outline", label: "卷纲与近纲", icon: BookOpen },
  { key: "chapters", label: "章节", icon: LibraryBig },
];

interface Props {
  bookId: string;
  onBack: () => void;
  onBookChanged?: () => void;
}

export function BookDetailPage({ bookId, onBack, onBookChanged }: Props) {
  const [book, setBook] = useState<Book | null>(null);
  const [section, setSection] = useState<Section>("worldview");
  const [running, setRunning] = useState(false);
  const { toast } = useToast();

  const load = useCallback(async () => {
    try {
      const b = await fetchBook(bookId);
      setBook(b);
      setRunning(b.pipeline_status === "running");
    } catch {
      // 书可能已被删除
    }
  }, [bookId]);

  useEffect(() => { load(); }, [load]);

  // 管线运行中轮询状态
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(load, 3000);
    return () => clearInterval(timer);
  }, [running, load]);

  const handleRunningChange = useCallback((r: boolean) => {
    if (r) setRunning(true);
  }, []);

  const remove = async () => {
    if (!window.confirm(`确定将《${book?.title}》移入回收站吗？`)) return;
    await deleteBook(bookId);
    toast({ title: "已移入回收站", description: `《${book?.title}》可在书籍管理的回收站中恢复` });
    onBookChanged?.();
    onBack();
  };

  if (!book) {
    return <div className="flex justify-center py-16"><Loader2 className="w-6 h-6 animate-spin text-muted-foreground" /></div>;
  }

  const currentMenu = MENU.find((m) => m.key === section)!;

  return (
    <div className="flex gap-4 h-full">
      {/* 侧边栏 */}
      <aside className="w-56 shrink-0 space-y-4">
        <Button type="button" variant="ghost" size="sm" onClick={onBack} className="w-full justify-start">
          <ArrowLeft className="w-4 h-4 mr-1" />返回书架
        </Button>

        {/* 书封面 */}
        <div className="rounded-lg border border-border/40 overflow-hidden bg-card">
          <div className="aspect-[3/4] bg-white flex items-center justify-center p-3">
            {book.cover ? (
              <img src={book.cover} alt={book.title} className="w-full h-full object-cover" />
            ) : (
              <div className="text-center px-2">
                <div className="text-slate-900 font-bold text-lg leading-snug break-words">{book.title}</div>
              </div>
            )}
          </div>
          <div className="p-2 space-y-1.5">
            <div className="text-xs text-muted-foreground line-clamp-2">{book.description || "暂无简介"}</div>
            {book.tags.length > 0 && (
              <div className="flex flex-wrap gap-1">
                {book.tags.map((t) => <Badge key={t} variant="secondary" className="text-[10px]">{t}</Badge>)}
              </div>
            )}
            <div className="text-[11px] text-muted-foreground flex items-center gap-1">
              {running ? (
                <><Loader2 className="w-3 h-3 animate-spin" aria-hidden="true" />管线运行中</>
              ) : book.pipeline_status === "error" ? (
                <><AlertCircle className="w-3 h-3 text-red-400" aria-hidden="true" />生成出错</>
              ) : (
                <><CircleDot className="w-3 h-3" aria-hidden="true" />{book.pipeline_status === "done" ? "已生成" : "待生成"}</>
              )}
            </div>
          </div>
        </div>

        {/* 菜单 */}
        <nav className="space-y-1">
          {MENU.map((m) => {
            const Icon = m.icon;
            return (
              <button
                key={m.key}
                type="button"
                onClick={() => setSection(m.key)}
                className={`w-full flex items-center gap-2 px-3 py-2 rounded-lg text-sm transition-colors ${section === m.key ? "bg-primary/10 text-primary" : "hover:bg-accent"}`}
              >
                <Icon size={15} aria-hidden="true" />
                {m.label}
              </button>
            );
          })}
        </nav>

        <div className="pt-2 space-y-2 border-t border-border/40">
          <div className="text-[11px] text-muted-foreground px-1">
            创作会话：{book.main_session_id ? book.main_session_id.slice(0, 8) : "未绑定"}
          </div>
          {book.main_session_id ? (
            <Button type="button" variant="outline" size="sm" className="w-full" onClick={() => { navigator.clipboard.writeText(book.main_session_id); toast({ title: "会话 ID 已复制", description: "在对话页选择该会话即可继续创作对话" }); }}>
              <MessagesSquare className="w-3.5 h-3.5 mr-1" />进入创作会话
            </Button>
          ) : (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="w-full"
              disabled={running}
              onClick={async () => {
                try {
                  await bindBookSession(bookId);
                  toast({ title: "已创建创作会话", description: "现在可以在各分类页生成内容了" });
                  await load();
                } catch {
                  toast({ title: "创建失败", description: "无法创建创作会话，请重试", variant: "destructive" });
                }
              }}
            >
              <MessagesSquare className="w-3.5 h-3.5 mr-1" />创建创作会话
            </Button>
          )}
          <Button type="button" variant="ghost" size="sm" className="w-full text-red-400 hover:text-red-300" onClick={remove}>
            <Trash2 className="w-3.5 h-3.5 mr-1" />删除书籍
          </Button>
        </div>
      </aside>

      {/* 内容区 */}
      <div className="flex-1 min-w-0 overflow-y-auto pr-1">
        <div className="flex items-center justify-between mb-3">
          <h2 className="text-lg font-semibold flex items-center gap-2">
            {(() => { const Icon = currentMenu.icon; return <Icon className="w-5 h-5 text-primary" aria-hidden="true" />; })()}
            {currentMenu.label}
          </h2>
          <div className="text-xs text-muted-foreground">
            世界{book.counts.worldview} · 角色{book.counts.characters} · 章节{book.counts.chapters}
          </div>
        </div>

        {section === "worldview" && <WorldviewView bookId={bookId} onRunningChange={handleRunningChange} />}
        {section === "characters" && <CharactersView bookId={bookId} onRunningChange={handleRunningChange} />}
        {section === "documents" && <DocumentsView bookId={bookId} onRunningChange={handleRunningChange} />}
        {section === "outline" && <OutlineView bookId={bookId} onRunningChange={handleRunningChange} />}
        {section === "chapters" && <ChaptersView bookId={bookId} onRunningChange={handleRunningChange} />}
      </div>
    </div>
  );
}
