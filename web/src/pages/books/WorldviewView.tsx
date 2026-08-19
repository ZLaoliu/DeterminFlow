/**
 * 世界观视图：文档式垂直排版 + 实体块卡片。
 * 一级/二级为标题展示（维度），实体块（一组字段如 时代/事件/长期影响）为一卡片，
 * 卡片内字段按序排列（label: value），内容全展开；点卡片弹出字段级编辑。
 */
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Plus, Trash2, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/use-toast";
import {
  WorldviewItem, listWorldview, createWorldview, updateWorldview, deleteWorldview,
} from "@/lib/booksApi";
import { PipelineRunner } from "./PipelineRunner";
import { RevisionButton } from "./RevisionButton";
import { parseMarkdownTable, serializeMarkdownTable, type MarkdownTableData } from "./bookContentUtils";

interface Props {
  bookId: string;
  onRunningChange?: (running: boolean) => void;
}

interface FieldDraft { label: string; value: string; }

interface EditingWorldviewCard {
  itemId: string;
  cardBlock: number;
  cardIndex: number;
  title: string;
  mode: "fields" | "content" | "whole";
  fields: FieldDraft[];
  content: string;
  table: MarkdownTableData | null;
}

function MarkdownTable({ table }: { table: MarkdownTableData }) {
  return <div className="overflow-x-auto rounded border border-border/40"><table className="w-full min-w-[560px] table-fixed text-left text-xs"><thead className="bg-muted/40 text-muted-foreground"><tr>{table.headers.map((header, index) => <th key={`${header}-${index}`} className="border-b border-r border-border/40 px-3 py-2 font-medium last:border-r-0">{header}</th>)}</tr></thead><tbody>{table.rows.map((row, rowIndex) => <tr key={rowIndex} className="border-b border-border/30 last:border-b-0">{row.map((cell, cellIndex) => <td key={cellIndex} className="border-r border-border/30 px-3 py-2 align-top whitespace-pre-wrap leading-relaxed text-slate-200 last:border-r-0">{cell || "（未填写）"}</td>)}</tr>)}</tbody></table></div>;
}

/** 实体块卡片：标题 + 字段列表（label: value 行） */
function EntityCard({
  title, fields, content, onEdit, onDelete, onRevise,
}: {
  title: string; fields: FieldDraft[]; content: string; onEdit: () => void; onDelete: () => void; onRevise: () => ReactNode;
}) {
  return (
    <Card
      className="cursor-pointer hover:border-primary/50 hover:shadow-lg transition-all"
      onClick={onEdit}
      role="button"
      aria-label={`编辑 ${title}`}
    >
      <div className="p-4">
        <div className="flex items-start justify-between gap-2 mb-2">
          <div className="text-sm font-medium text-primary">{title}</div>
          <div className="flex items-center gap-1">
            {onRevise()}
            <button
              type="button"
              aria-label={`删除 ${title}`}
              onClick={(e) => { e.stopPropagation(); onDelete(); }}
              className="p-1 text-muted-foreground opacity-0 hover:opacity-100 hover:text-red-400 transition-opacity"
            >
              <Trash2 size={13} />
            </button>
          </div>
        </div>
        {fields.length > 0 ? (
          <div className="space-y-2">
            {fields.map((f, i) => (
              <div key={i} className="flex gap-2 text-sm">
                <span className="shrink-0 w-24 text-muted-foreground">{f.label}</span>
                <div className="min-w-0 flex-1 text-slate-300 whitespace-pre-wrap leading-relaxed">{parseMarkdownTable(f.value || "") ? <MarkdownTable table={parseMarkdownTable(f.value || "")!} /> : f.value || "（空）"}</div>
              </div>
            ))}
          </div>
        ) : (
          parseMarkdownTable(content) ? <MarkdownTable table={parseMarkdownTable(content)!} /> : <div className="text-sm leading-relaxed whitespace-pre-wrap text-slate-300">{content}</div>
        )}
      </div>
    </Card>
  );
}

export function WorldviewView({ bookId, onRunningChange }: Props) {
  const [items, setItems] = useState<WorldviewItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState<EditingWorldviewCard | null>(null);
  const [showNew, setShowNew] = useState(false);
  const [newForm, setNewForm] = useState({ category: "世界六维", title: "", content: "" });
  const [saving, setSaving] = useState(false);
  const { toast } = useToast();

  const load = useCallback(async () => {
    try {
      setItems(await listWorldview(bookId));
    } finally {
      setLoading(false);
    }
  }, [bookId]);

  useEffect(() => { load(); }, [load]);

  const saveEntity = async () => {
    if (!editing) return;
    setSaving(true);
    try {
      const content = editing.table ? serializeMarkdownTable(editing.table) : editing.content;
      const fields = editing.table && editing.fields.length === 1
        ? [{ ...editing.fields[0], value: content }]
        : editing.fields;
      const updates = editing.mode === "fields"
        ? {
            card_block: editing.cardBlock,
            card_index: editing.cardIndex,
            entity_fields: fields,
          }
        : editing.mode === "content"
          ? {
              card_block: editing.cardBlock,
              card_index: editing.cardIndex,
              section_content: content,
            }
          : { content };
      await updateWorldview(bookId, editing.itemId, updates);
      toast({ title: "已保存", description: "内容已更新" });
      setEditing(null);
      await load();
    } finally {
      setSaving(false);
    }
  };

  const saveNew = async () => {
    if (!newForm.title.trim()) return;
    setSaving(true);
    try {
      await createWorldview(bookId, newForm);
      toast({ title: "已创建" });
      setShowNew(false);
      setNewForm({ category: "世界六维", title: "", content: "" });
      await load();
    } finally {
      setSaving(false);
    }
  };

  const remove = async (item: WorldviewItem) => {
    await deleteWorldview(bookId, item.id);
    toast({ title: "已删除", description: item.title });
    await load();
  };

  if (loading) return <div className="flex justify-center py-16"><Loader2 className="w-6 h-6 animate-spin text-muted-foreground" /></div>;

  return (
    <div className="space-y-6">
      <PipelineRunner
        bookId={bookId}
        stage="worldview"
        stageLabel="世界观"
        placeholder="输入世界观修改要求（如：补充天机锁的边界；调整力量体系；按「维度→条目→字段」整理）…"
        onDone={load}
        onRunningChange={onRunningChange}
        hasData={items.length > 0}
      />

      <div className="flex items-center justify-between">
        <p className="text-xs text-muted-foreground">维度为标题，实体块为卡片（点卡片编辑字段），下滑浏览全部</p>
        <Button type="button" size="sm" variant="outline" onClick={() => setShowNew(true)}>
          <Plus className="w-4 h-4 mr-1" />新建条目
        </Button>
      </div>

      {items.length === 0 ? (
        <p className="text-sm text-muted-foreground text-center py-8">还没有世界观，用上方卡片生成，或手动新建</p>
      ) : (
        <div className="space-y-8">
          {items.map((item) => (
            <section key={item.id}>
              {/* 维度标题（二级） */}
              <h3 className="text-lg font-semibold text-slate-200 border-b border-border/30 pb-2 mb-4">
                {item.title}
              </h3>
              <div className="space-y-3">
                {item.sections && item.sections.length > 0 ? (
                  item.sections.map((sec, idx) => {
                    const children = sec.children || [];
                    if (children.length > 0) {
                      return (
                        <div key={idx}>
                          {/* 块标题（三级，如 重大事件/宗教/势力） */}
                          <h4 className="text-sm font-semibold text-slate-300 mt-4 mb-2">{sec.title}</h4>
                          <div className="space-y-2">
                            {children.map((child, cidx) => (
                              <EntityCard
                                key={cidx}
                                title={child.title}
                                fields={child.fields || []}
                                content={child.content || ""}
                                onEdit={() => setEditing({
                                  itemId: item.id, cardBlock: idx, cardIndex: cidx,
                                  title: child.title,
                                  mode: child.fields?.length ? "fields" : "content",
                                  fields: (child.fields || []).map((f) => ({ label: f.label, value: f.value })),
                                  content: child.content || "",
                                  table: child.fields?.length === 1 ? parseMarkdownTable(child.fields[0].value || "") : child.fields?.length ? null : parseMarkdownTable(child.content || ""),
                                })}
                                onDelete={() => remove(item)}
                                onRevise={() => <RevisionButton
                                  bookId={bookId} stage="worldview" onDone={load} onRunningChange={onRunningChange}
                                  target={{ source_id: item.id, logical_role: "worldview", section_path: [item.title, sec.title, child.title], title: child.title, content: (child.fields || []).length ? (child.fields || []).map((field) => `${field.label}：${field.value}`).join("\n") : child.content || "" }}
                                />}
                              />
                            ))}
                          </div>
                        </div>
                      );
                    }
                    return (
                      <EntityCard
                        key={idx}
                        title={sec.title}
                        fields={[{ label: "内容", value: sec.content || "" }]}
                        content={sec.content || ""}
                        onEdit={() => setEditing({
                          itemId: item.id, cardBlock: -1, cardIndex: idx,
                          title: sec.title, mode: "content", fields: [], content: sec.content || "",
                          table: parseMarkdownTable(sec.content || ""),
                        })}
                        onDelete={() => remove(item)}
                        onRevise={() => <RevisionButton
                          bookId={bookId} stage="worldview" onDone={load} onRunningChange={onRunningChange}
                          target={{ source_id: item.id, logical_role: "worldview", section_path: [item.title, sec.title], title: sec.title, content: sec.content || "" }}
                        />}
                      />
                    );
                  })
                ) : (
                  <EntityCard
                    title={item.title}
                    fields={[{ label: "内容", value: item.content || "" }]}
                    content={item.content || ""}
                    onEdit={() => setEditing({
                      itemId: item.id, cardBlock: -1, cardIndex: -1,
                      title: item.title, mode: "whole", fields: [], content: item.content || "",
                      table: parseMarkdownTable(item.content || ""),
                    })}
                    onDelete={() => remove(item)}
                    onRevise={() => <RevisionButton
                      bookId={bookId} stage="worldview" onDone={load} onRunningChange={onRunningChange}
                      target={{ source_id: item.id, logical_role: "worldview", section_path: [item.title], title: item.title, content: item.content || "" }}
                    />}
                  />
                )}
              </div>
            </section>
          ))}
        </div>
      )}

      {/* 编辑实体块（字段级） */}
      {editing && (
        <Dialog open onOpenChange={(open) => !open && setEditing(null)}>
          <DialogContent>
            <DialogHeader><DialogTitle>编辑 · {editing.title}</DialogTitle></DialogHeader>
            <div className="space-y-3 max-h-[60vh] overflow-y-auto pr-1">
              {editing.table ? <div className="overflow-x-auto rounded border border-border/50"><table className="w-full min-w-[720px] table-fixed text-xs"><thead><tr>{editing.table.headers.map((header, columnIndex) => <th key={columnIndex} className="border-b border-r border-border/40 p-2 last:border-r-0"><Input value={header} aria-label={`第 ${columnIndex + 1} 列标题`} onChange={(e) => { if (!editing.table) return; const headers = [...editing.table.headers]; headers[columnIndex] = e.target.value; setEditing({ ...editing, table: { ...editing.table, headers } }); }} /></th>)}</tr></thead><tbody>{editing.table.rows.map((row, rowIndex) => <tr key={rowIndex} className="border-b border-border/30 last:border-b-0">{row.map((cell, columnIndex) => <td key={columnIndex} className="border-r border-border/30 p-2 align-top last:border-r-0"><Textarea rows={3} value={cell} aria-label={`第 ${rowIndex + 1} 行第 ${columnIndex + 1} 列`} onChange={(e) => { if (!editing.table) return; const rows = editing.table.rows.map((currentRow) => [...currentRow]); rows[rowIndex][columnIndex] = e.target.value; setEditing({ ...editing, table: { ...editing.table, rows } }); }} /></td>)}</tr>)}</tbody></table></div> : editing.mode === "fields" ? editing.fields.map((f, i) => (
                <div key={i} className="space-y-1">
                  <Label>{f.label}</Label>
                  <Textarea
                    rows={f.value.length > 60 ? 4 : 2}
                    value={f.value}
                    onChange={(e) => {
                      const fields = [...editing.fields];
                      fields[i] = { ...fields[i], value: e.target.value };
                      setEditing({ ...editing, fields });
                    }}
                  />
                </div>
              )) : (
                <div className="space-y-1">
                  <Label htmlFor="worldview-card-content">内容</Label>
                  <Textarea
                    id="worldview-card-content"
                    rows={Math.min(16, Math.max(5, editing.content.split("\n").length + 2))}
                    value={editing.content}
                    onChange={(e) => setEditing({ ...editing, content: e.target.value })}
                  />
                </div>
              )}
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setEditing(null)}>取消</Button>
              <Button type="button" onClick={saveEntity} disabled={saving}>
                {saving ? <Loader2 className="w-4 h-4 animate-spin mr-1" /> : null}保存
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}

      {/* 新建条目 */}
      {showNew && (
        <Dialog open onOpenChange={(open) => !open && setShowNew(false)}>
          <DialogContent>
            <DialogHeader><DialogTitle>新建世界观条目</DialogTitle></DialogHeader>
            <div className="space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1">
                  <Label htmlFor="wv-new-cat">维度</Label>
                  <Input id="wv-new-cat" value={newForm.category} onChange={(e) => setNewForm({ ...newForm, category: e.target.value })} placeholder="如：核心法则" />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="wv-new-title">条目名</Label>
                  <Input id="wv-new-title" value={newForm.title} onChange={(e) => setNewForm({ ...newForm, title: e.target.value })} placeholder="如：天机锁" />
                </div>
              </div>
              <div className="space-y-1">
                <Label htmlFor="wv-new-content">内容</Label>
                <Textarea id="wv-new-content" rows={8} value={newForm.content} onChange={(e) => setNewForm({ ...newForm, content: e.target.value })} placeholder="- **代价**：…\n- **边界**：…" />
              </div>
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setShowNew(false)}>取消</Button>
              <Button type="button" onClick={saveNew} disabled={saving || !newForm.title.trim()}>
                {saving ? <Loader2 className="w-4 h-4 animate-spin mr-1" /> : null}创建
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </div>
  );
}
