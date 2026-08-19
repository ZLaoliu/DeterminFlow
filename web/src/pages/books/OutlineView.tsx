/** 合并后的卷纲/近纲：卷列表 → 卷信息 → 章节列表 → 章节信息。 */
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { ChevronLeft, Loader2, Pencil } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { OutlineData, OutlineNode, fetchOutline, updateOutline } from "@/lib/booksApi";
import { PipelineRunner } from "./PipelineRunner";
import { RevisionButton } from "./RevisionButton";
import { parseMarkdownTable } from "./bookContentUtils";

interface Props { bookId: string; onRunningChange?: (running: boolean) => void; }
const VOLUME_FIELDS = ["章节定位", "三幕功能标注", "核心冲突", "本卷关键节点", "本卷出场角色", "卷末落点", "风格基调"];
const CHAPTER_FIELDS = ["情节摘要", "节奏", "世界时间推进", "关键冲突", "章末钩子"];
const FIELD_ALIASES: Record<string, string[]> = {
  "章节定位": ["章节定位", "卷定位", "本卷定位", "叙事定位"], "三幕功能标注": ["三幕功能标注", "三幕功能", "三幕标注"], "核心冲突": ["核心冲突"],
  "本卷关键节点": ["本卷关键节点", "关键节点", "本卷节点"], "本卷出场角色": ["本卷出场角色", "出场角色", "角色出场"],
  "卷末落点": ["卷末落点", "卷末状态", "本卷落点"], "风格基调": ["风格基调", "风格", "叙事风格"],
};
function valueOf(fields: Record<string, string>, name: string) { return (FIELD_ALIASES[name] || [name]).map((key) => fields[key]).find(Boolean) || ""; }
function collectChapters(node: OutlineNode): OutlineNode[] { const out: OutlineNode[] = []; const walk = (items: OutlineNode[]) => items.forEach((item) => { if (item.level === "chapter") out.push(item); walk(item.children || []); }); walk(node.children || []); return out; }
function countChapters(node: OutlineNode) { return collectChapters(node).length; }

interface StructuredItem { label?: string; value: string; }

function cleanMarkdown(text: string) {
  return text
    .replace(/\*\*(.*?)\*\*/g, "$1")
    .replace(/^#{1,6}\s+/, "")
    .trim();
}

function parseStructuredItems(value: string): StructuredItem[] {
  const lines = (value || "").split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  if (!lines.length) return [{ value: "" }];
  const items: StructuredItem[] = [];
  for (const line of lines) {
    // 真实卷纲常见形式：- **第一幕·建立**（约第1-4章）：正文
    const bold = line.match(/^(?:[-*+]\s*)?\*\*(.+?)\*\*\s*([^：:]*)[：:]\s*(.*)$/);
    const boldWithoutColon = line.match(/^(?:[-*+]\s*)?\*\*(.+?)\*\*\s*(.*)$/);
    const labelled = line.match(/^(?:[-*]\s*|\d+[.、)]\s*)([^：:]+)[：:]\s*(.*)$/);
    const numbered = line.match(/^\d+[.、)]\s*(.*)$/);
    const bullet = line.match(/^[-*+]\s+(.*)$/);
    if (bold) {
      const suffix = cleanMarkdown(bold[2]);
      items.push({ label: `${cleanMarkdown(bold[1])}${suffix}`, value: cleanMarkdown(bold[3]) });
    } else if (boldWithoutColon) {
      items.push({ label: cleanMarkdown(boldWithoutColon[1]), value: cleanMarkdown(boldWithoutColon[2]) });
    } else if (labelled) {
      items.push({ label: cleanMarkdown(labelled[1]), value: cleanMarkdown(labelled[2]) });
    } else if (numbered) {
      items.push({ value: cleanMarkdown(numbered[1]) });
    } else if (bullet) {
      items.push({ value: cleanMarkdown(bullet[1]) });
    } else if (items.length) {
      items[items.length - 1].value = `${items[items.length - 1].value}\n${cleanMarkdown(line)}`.trim();
    } else {
      items.push({ value: cleanMarkdown(line) });
    }
  }
  return items;
}

function FieldCard({ name, item, index, onEdit, onRevise }: { name: string; item: StructuredItem; index: number; onEdit: (index: number) => void; onRevise: () => ReactNode }) {
  const table = parseMarkdownTable(item.value || "");
  const title = index === 0 && !item.label ? name : item.label || `${name} ${index + 1}`;
  return <Card className="cursor-pointer border-border/40 bg-slate-800/40 hover:border-primary/50" onClick={() => onEdit(index)} role="button" aria-label={`编辑${title}`}><div className="p-3"><div className="flex items-center justify-between gap-2 text-xs font-medium text-primary mb-1"><span>{title}</span><div className="flex items-center gap-1">{onRevise()}<Pencil className="w-3 h-3 opacity-60" /></div></div><div className={`text-sm whitespace-pre-wrap leading-relaxed ${item.value ? "text-slate-300" : "text-muted-foreground"}`}>{table ? <div className="overflow-x-auto"><table className="min-w-full text-xs"><thead><tr>{table.headers.map((h, i) => <th key={i} className="px-2 py-1 text-left bg-muted/40">{h}</th>)}</tr></thead><tbody>{table.rows.map((row, i) => <tr key={i} className="border-t border-border/30">{row.map((cell, j) => <td key={j} className="px-2 py-1 align-top">{cell}</td>)}</tr>)}</tbody></table></div> : item.value || "未填写"}</div></div></Card>;
}

function FieldCards({ name, value, onEdit, onRevise }: { name: string; value: string; onEdit: (index: number) => void; onRevise: (item: StructuredItem, index: number) => ReactNode }) {
  return <>{parseStructuredItems(value).map((item, index) => <FieldCard key={`${name}-${index}`} name={name} item={item} index={index} onEdit={onEdit} onRevise={() => onRevise(item, index)} />)}</>;
}

function serializeOutline(tree: OutlineNode[]) {
  const lines: string[] = [];
  const render = (node: OutlineNode) => { const hash = node.level === "volume" ? "#" : node.level === "arc" ? "##" : "###"; lines.push(`${hash} ${node.title}`); if (node.level === "volume") for (const [name, value] of Object.entries(node.fields)) lines.push(`### ${name}\n${value || ""}`); else for (const [name, value] of Object.entries(node.fields)) lines.push(`- **${name}**：${value || ""}`); for (const child of node.children || []) render(child); lines.push(""); };
  tree.forEach(render); return lines.join("\n").trim();
}

export function OutlineView({ bookId, onRunningChange }: Props) {
  const [data, setData] = useState<OutlineData | null>(null); const [loading, setLoading] = useState(true); const [volume, setVolume] = useState<OutlineNode | null>(null); const [chapter, setChapter] = useState<OutlineNode | null>(null); const [editing, setEditing] = useState<{ node: OutlineNode; field: string; value: string; index: number } | null>(null);
  const load = useCallback(async () => { try { setData(await fetchOutline(bookId, "near")); setVolume(null); setChapter(null); } finally { setLoading(false); } }, [bookId]);
  useEffect(() => { load(); }, [load]);
  if (loading) return <div className="flex justify-center py-16"><Loader2 className="w-6 h-6 animate-spin" /></div>;
  const save = async () => { if (!editing || !data) return; const next = structuredClone(data.tree) as OutlineNode[]; const replace = (items: OutlineNode[]): boolean => items.some((item) => { if (item.id === editing.node.id) { const parts = parseStructuredItems(item.fields[editing.field] || ""); parts[editing.index] = { ...parts[editing.index], value: editing.value }; item.fields[editing.field] = parts.map((part, index) => part.label ? `- **${part.label}**：${part.value}` : `${index + 1}. ${part.value}`).join("\n"); return true; } return replace(item.children || []); }); replace(next); const kind = data.source?.toLowerCase().includes("volume_outline") ? "volume" : "near"; await updateOutline(bookId, kind, serializeOutline(next)); setEditing(null); await load(); };
  const editField = (node: OutlineNode, field: string, value: string, index: number) => { const item = parseStructuredItems(value)[index] || { value: "" }; setEditing({ node, field, value: item.value, index }); };
  const volumes = data?.tree || [];
  const revisionButton = (node: OutlineNode, field: string, item: StructuredItem, index: number) => <RevisionButton bookId={bookId} stage="near_outline" onDone={load} onRunningChange={onRunningChange} target={{ source_id: node.id, logical_role: node.level === "chapter" ? "near_outline" : "volume_outline", section_path: [node.title, field, String(index)], title: item.label || field, field, content: item.value || "" }} />;
  return <div className="space-y-4"><PipelineRunner bookId={bookId} stage="near_outline" stageLabel="卷纲与近纲" placeholder="可输入多条卷纲、阶段或章节规划的修改意见…" onDone={load} onRunningChange={onRunningChange} hasData={volumes.length > 0} />
    {!volume && <>{data?.source && <div className="text-[11px] text-muted-foreground">数据来源：{data.source}</div>}{volumes.length === 0 ? <p className="py-8 text-center text-sm text-muted-foreground">还没有卷纲与近纲内容</p> : <div className="space-y-3">{volumes.map((item) => <Card key={item.id} className="cursor-pointer hover:border-primary/50" onClick={() => setVolume(item)}><div className="p-4"><div className="text-sm font-semibold text-primary">{item.title}</div><div className="mt-2 text-xs text-muted-foreground">{countChapters(item)} 章 · {Object.keys(item.fields).length} 项卷设定</div></div></Card>)}</div>}</>}
    {volume && !chapter && <><button type="button" onClick={() => setVolume(null)} className="flex items-center gap-1 text-xs text-muted-foreground hover:text-primary"><ChevronLeft className="w-3.5 h-3.5" />返回卷列表</button><h3 className="text-base font-semibold">{volume.title}</h3><div className="space-y-3">{VOLUME_FIELDS.map((name) => <FieldCards key={name} name={name} value={valueOf(volume.fields, name)} onEdit={(index) => editField(volume, name, valueOf(volume.fields, name), index)} onRevise={(item, index) => revisionButton(volume, name, item, index)} />)}</div><div className="pt-2"><div className="mb-2 text-xs font-medium text-muted-foreground">卷内章节</div><div className="space-y-2">{collectChapters(volume).map((item) => <Card key={item.id} className="cursor-pointer hover:border-primary/50" onClick={() => setChapter(item)}><div className="p-3 text-sm text-slate-200">{item.title}</div></Card>)}</div></div></>}
    {volume && chapter && <><button type="button" onClick={() => setChapter(null)} className="flex items-center gap-1 text-xs text-muted-foreground hover:text-primary"><ChevronLeft className="w-3.5 h-3.5" />返回章节列表</button><h3 className="text-base font-semibold">{chapter.title}</h3><div className="space-y-3">{CHAPTER_FIELDS.map((name) => <FieldCards key={name} name={name} value={chapter.fields[name] || ""} onEdit={(index) => editField(chapter, name, chapter.fields[name] || "", index)} onRevise={(item, index) => revisionButton(chapter, name, item, index)} />)}</div></>}
    {editing && <Dialog open onOpenChange={(open) => !open && setEditing(null)}><DialogContent><DialogHeader><DialogTitle>编辑 · {editing.field}</DialogTitle></DialogHeader><div className="space-y-2"><Label>{editing.field}</Label><Textarea rows={Math.min(16, Math.max(5, editing.value.split("\n").length + 2))} value={editing.value} onChange={(e) => setEditing({ ...editing, value: e.target.value })} /></div><DialogFooter><Button variant="outline" onClick={() => setEditing(null)}>取消</Button><Button onClick={save}>保存</Button></DialogFooter></DialogContent></Dialog>}
  </div>;
}
