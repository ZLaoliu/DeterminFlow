/** 故事宏观规划 Workflow 生成的规则文档。 */
import { useCallback, useEffect, useState } from "react";
import { FileCog, Loader2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/use-toast";
import { BookDocument, ContentSection, listBookDocuments, updateBookDocument } from "@/lib/booksApi";
import { parseMarkdownTable, serializeMarkdownTable, updateSectionAtPath, serializeDocumentSections, type MarkdownTableData } from "./bookContentUtils";
import { PipelineRunner } from "./PipelineRunner";

interface Props { bookId: string; onRunningChange?: (running: boolean) => void; }
interface FieldDraft { label: string; value: string; }
interface Editing { doc: BookDocument; path: number[]; title: string; fields: FieldDraft[]; content: string; mode: "fields" | "content" | "whole"; table: MarkdownTableData | null; }

function TablePreview({ content }: { content: string }) {
  const table = parseMarkdownTable(content);
  if (!table) return <div className="whitespace-pre-wrap leading-relaxed text-slate-300">{content || "（空）"}</div>;
  return (
    <div className="overflow-x-auto rounded border border-border/50">
      <table className="min-w-full text-xs">
        <thead className="bg-muted/40"><tr>{table.headers.map((h) => <th key={h} className="px-3 py-2 text-left font-medium whitespace-nowrap">{h}</th>)}</tr></thead>
        <tbody>{table.rows.map((row, i) => <tr key={i} className="border-t border-border/30">{row.map((cell, j) => <td key={j} className="px-3 py-2 align-top whitespace-pre-wrap">{cell}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

function LeafCard({ section, onEdit }: { section: ContentSection; onEdit: () => void }) {
  return <Card className="cursor-pointer hover:border-primary/50 transition-colors" onClick={onEdit} role="button" aria-label={`编辑 ${section.title}`}>
    <div className="p-3"><div className="text-sm font-medium text-primary mb-2">{section.title}</div>
      {section.fields?.length ? <div className="space-y-1.5">{section.fields.map((f) => <div key={f.label} className="flex gap-2 text-sm"><span className="w-24 shrink-0 text-muted-foreground">{f.label}</span><div className="min-w-0 flex-1">{<TablePreview content={f.value || ""} />}</div></div>)}</div> : <TablePreview content={section.content || ""} />}
    </div>
  </Card>;
}

export function DocumentsView({ bookId, onRunningChange }: Props) {
  const [documents, setDocuments] = useState<BookDocument[]>([]);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState<Editing | null>(null);
  const [saving, setSaving] = useState(false);
  const { toast } = useToast();
  const load = useCallback(async () => { try { setDocuments(await listBookDocuments(bookId)); } finally { setLoading(false); } }, [bookId]);
  useEffect(() => { load(); }, [load]);

  const openEdit = (doc: BookDocument, section: ContentSection, path: number[]) => {
    const fields = (section.fields || []).map((f) => ({ label: f.label, value: f.value }));
    setEditing({ doc, path, title: section.title, fields, content: section.content || "", mode: fields.length ? "fields" : "content", table: fields.length === 1 ? parseMarkdownTable(fields[0].value || "") : fields.length ? null : parseMarkdownTable(section.content || "") });
  };
  const save = async () => {
    if (!editing) return;
    setSaving(true);
    try {
      const content = editing.table ? serializeMarkdownTable(editing.table) : editing.content;
      const fields = editing.table && editing.fields.length === 1 ? [{ ...editing.fields[0], value: content }] : editing.fields;
      const sections = editing.mode === "whole" ? editing.doc.sections : updateSectionAtPath(editing.doc.sections, editing.path, (section) => editing.mode === "fields" ? { ...section, fields, content: "" } : { ...section, content });
      await updateBookDocument(bookId, editing.doc.id, serializeDocumentSections(sections));
      toast({ title: "已保存", description: `${editing.doc.title} · ${editing.title}` }); setEditing(null); await load();
    } finally { setSaving(false); }
  };
  if (loading) return <div className="flex justify-center py-16"><Loader2 className="w-6 h-6 animate-spin text-muted-foreground" /></div>;
  return <div className="space-y-6">
    <PipelineRunner bookId={bookId} stage="story_rules" stageLabel="故事宏观规则" placeholder="输入故事规则、文风、伏笔或叙事约束的修改要求…" onDone={load} onRunningChange={onRunningChange} />
    <div className="flex items-center gap-2 text-xs text-muted-foreground"><FileCog className="w-4 h-4" />故事宏观规则 · 标题分级，最末级卡片可编辑</div>
    {documents.length === 0 ? <p className="py-8 text-center text-sm text-muted-foreground">还没有故事宏观规则</p> : <div className="space-y-8">{documents.map((doc) => <section key={doc.id}><div className="flex items-center gap-2 border-b border-border/30 pb-2 mb-4"><h3 className="text-lg font-semibold">{doc.title}</h3><Badge variant="outline" className="text-[10px]">{doc.source}</Badge></div><DocumentTree doc={doc} sections={doc.sections} path={[]} onEdit={openEdit} /></section>)}</div>}
    {editing && <Dialog open onOpenChange={(open) => !open && setEditing(null)}><DialogContent><DialogHeader><DialogTitle>编辑 · {editing.title}</DialogTitle></DialogHeader><div className="space-y-3 max-h-[60vh] overflow-y-auto">{editing.table ? <div className="overflow-x-auto rounded border border-border/50"><table className="w-full min-w-[720px] table-fixed text-xs"><thead><tr>{editing.table.headers.map((header, columnIndex) => <th key={columnIndex} className="border-b border-r border-border/40 p-2 last:border-r-0"><Input value={header} aria-label={`第 ${columnIndex + 1} 列标题`} onChange={(e) => { if (!editing.table) return; const headers = [...editing.table.headers]; headers[columnIndex] = e.target.value; setEditing({ ...editing, table: { ...editing.table, headers } }); }} /></th>)}</tr></thead><tbody>{editing.table.rows.map((row, rowIndex) => <tr key={rowIndex} className="border-b border-border/30 last:border-b-0">{row.map((cell, columnIndex) => <td key={columnIndex} className="border-r border-border/30 p-2 align-top last:border-r-0"><Textarea rows={3} value={cell} aria-label={`第 ${rowIndex + 1} 行第 ${columnIndex + 1} 列`} onChange={(e) => { if (!editing.table) return; const rows = editing.table.rows.map((currentRow) => [...currentRow]); rows[rowIndex][columnIndex] = e.target.value; setEditing({ ...editing, table: { ...editing.table, rows } }); }} /></td>)}</tr>)}</tbody></table></div> : editing.mode === "fields" ? editing.fields.map((f, i) => <div key={i} className="space-y-1"><Label>{f.label}</Label><Textarea value={f.value} rows={f.value.length > 60 ? 4 : 2} onChange={(e) => { const fields = [...editing.fields]; fields[i] = { ...editing.fields[i], value: e.target.value }; setEditing({ ...editing, fields }); }} /></div>) : <Textarea rows={Math.min(18, Math.max(6, editing.content.split("\n").length + 2))} value={editing.content} onChange={(e) => setEditing({ ...editing, content: e.target.value })} />}</div><DialogFooter><Button type="button" variant="outline" onClick={() => setEditing(null)}>取消</Button><Button type="button" onClick={save} disabled={saving}>{saving ? <Loader2 className="w-4 h-4 animate-spin mr-1" /> : null}保存</Button></DialogFooter></DialogContent></Dialog>}
  </div>;
}

function DocumentTree({ doc, sections, path, onEdit }: { doc: BookDocument; sections: ContentSection[]; path: number[]; onEdit: (doc: BookDocument, section: ContentSection, path: number[]) => void }) {
  return <div className="space-y-4">{sections.map((section, index) => { const next = [...path, index]; const children = section.children || []; return children.length ? <div key={index}><h4 className="text-sm font-semibold text-slate-300 mb-2 mt-3">{section.title}</h4><DocumentTree doc={doc} sections={children} path={next} onEdit={onEdit} /></div> : <LeafCard key={index} section={section} onEdit={() => onEdit(doc, section, next)} />; })}</div>;
}
