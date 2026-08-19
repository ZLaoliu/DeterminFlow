/**
 * 角色视图：从上往下展开所有角色设定（垂直流）。
 * 每个角色：标题（姓名/身份）→ 内容字段平铺（身份/简介/性格…），点卡片编辑字段。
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
  Character, listCharacters, createCharacter, updateCharacter, deleteCharacter,
} from "@/lib/booksApi";
import { PipelineRunner } from "./PipelineRunner";
import { RevisionButton } from "./RevisionButton";
import {
  parseMarkdownTable,
  serializeCharacterSections,
  serializeMarkdownTable,
  updateSectionAtPath,
  type MarkdownTableData,
} from "./bookContentUtils";

interface Props {
  bookId: string;
  onRunningChange?: (running: boolean) => void;
}

interface FieldDraft { label: string; value: string; }

interface EditingCharacter {
  charId: string;
  name: string;
  path: number[];
  title: string;
  fields: FieldDraft[];
  content: string;
  table: MarkdownTableData | null;
  sections: CharacterSection[];
  wholeCharacter: boolean;
}

type CharacterSection = Character["sections"][number];

function MarkdownTable({ table }: { table: MarkdownTableData }) {
  return (
    <div className="overflow-x-auto rounded border border-border/40">
      <table className="w-full min-w-[560px] table-fixed text-left text-xs">
        <thead className="bg-muted/40 text-muted-foreground">
          <tr>
            {table.headers.map((header, index) => (
              <th key={`${header}-${index}`} className="border-b border-r border-border/40 px-3 py-2 font-medium last:border-r-0">
                {header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {table.rows.map((row, rowIndex) => (
            <tr key={rowIndex} className="border-b border-border/30 last:border-b-0">
              {row.map((cell, cellIndex) => (
                <td key={cellIndex} className="border-r border-border/30 px-3 py-2 align-top leading-relaxed text-slate-200 last:border-r-0">
                  {cell || "（未填写）"}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function LeafCard({ section, onEdit, onRevise }: { section: CharacterSection; onEdit: () => void; onRevise: () => ReactNode }) {
  const fields = section.fields?.length
    ? section.fields
    : [{ label: section.title, value: section.content }];
  const table = parseMarkdownTable(section.content || "");
  return (
    <Card
      className="cursor-pointer border-border/50 bg-card/70 hover:border-primary/50 hover:shadow-lg transition-all"
      onClick={onEdit}
      role="button"
      aria-label={`编辑 ${section.title}`}
    >
      <div className="p-3">
        <div className="mb-2 flex items-center justify-between gap-2"><div className="text-xs font-semibold text-primary">{section.title}</div>{onRevise()}</div>
        {table ? <MarkdownTable table={table} /> : (
          <div className="space-y-2">
            {fields.map((field, index) => (
              <div key={`${field.label}-${index}`} className="text-sm text-slate-200 whitespace-pre-wrap leading-relaxed">
                {parseMarkdownTable(field.value || "")
                  ? <MarkdownTable table={parseMarkdownTable(field.value || "")!} />
                  : field.value || "（未填写）"}
              </div>
            ))}
          </div>
        )}
      </div>
    </Card>
  );
}

function FieldTableCard({
  sections, paths, onEdit, onRevise,
}: {
  sections: CharacterSection[];
  paths: number[][];
  onEdit: (section: CharacterSection, path: number[]) => void;
  onRevise: (section: CharacterSection, path: number[]) => ReactNode;
}) {
  return (
    <Card className="overflow-hidden border-border/50 bg-card/70">
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <tbody>
            {sections.map((section, index) => {
              const value = section.fields?.[0]?.value ?? section.content;
              const table = parseMarkdownTable(value || "");
              return (
                <tr key={`${section.title}-${index}`} className="border-b border-border/40 last:border-b-0">
                  <th className="w-28 px-3 py-3 align-top text-xs font-semibold text-primary">{section.title}</th>
                  <td className="p-0">
                    <div className="flex items-start gap-1 px-2">
                      <button
                        type="button"
                        className="min-w-0 flex-1 px-1 py-3 text-left whitespace-pre-wrap leading-relaxed text-slate-200 hover:bg-muted/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/60"
                        onClick={() => onEdit(section, paths[index])}
                        aria-label={`编辑 ${section.title}`}
                      >
                        {table ? <MarkdownTable table={table} /> : value || "（未填写）"}
                      </button>
                      <div className="pt-2">{onRevise(section, paths[index])}</div>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function SectionTree({ section, path, onEdit, onRevise, depth = 0 }: {
  section: CharacterSection;
  path: number[];
  onEdit: (section: CharacterSection, path: number[]) => void;
  onRevise: (section: CharacterSection, path: number[]) => ReactNode;
  depth?: number;
}) {
  const children = section.children || [];
  const hasLeafContent = Boolean(section.content && !section.fields?.length);
  const isFieldTable = section.title.includes("弧线")
    && children.length > 0
    && children.every((child) => !child.children?.length && (child.fields?.length || child.content));
  return (
    <div className={depth > 0 ? "space-y-3" : "space-y-4"}>
      {children.length > 0 ? (
        <>
          <h4 className={depth === 0 ? "text-sm font-semibold text-foreground" : "text-xs font-semibold text-muted-foreground"}>
            {section.title}
          </h4>
          {hasLeafContent && (
            <LeafCard section={{ ...section, children: [] }} onEdit={() => onEdit(section, path)} onRevise={() => onRevise(section, path)} />
          )}
          {isFieldTable ? (
            <FieldTableCard
              sections={children}
              paths={children.map((_, index) => [...path, index])}
              onEdit={onEdit}
              onRevise={onRevise}
            />
          ) : (
            <div className={depth === 0 ? "space-y-4 pl-3 border-l border-border/40" : "space-y-3 pl-3 border-l border-border/30"}>
              {children.map((child, index) => (
                <SectionTree
                  key={`${child.title}-${index}`}
                  section={child}
                  path={[...path, index]}
                  onEdit={onEdit}
                  onRevise={onRevise}
                  depth={depth + 1}
                />
              ))}
            </div>
          )}
        </>
      ) : (
        <LeafCard section={section} onEdit={() => onEdit(section, path)} onRevise={() => onRevise(section, path)} />
      )}
    </div>
  );
}

function CharacterBlock({
  char, onEdit, onDelete, onRevise,
}: {
  char: Character;
  onEdit: (section: CharacterSection, path: number[]) => void;
  onDelete: () => void;
  onRevise: (section: CharacterSection, path: number[]) => ReactNode;
}) {
  return (
    <section className="space-y-4">
      <div className="flex items-start justify-between gap-3 border-b border-border/50 pb-3">
        <div>
          <h3 className="text-lg font-semibold text-primary">{char.name}</h3>
          {char.identity && <p className="text-sm text-muted-foreground mt-1">{char.identity}</p>}
        </div>
        <button
          type="button"
          aria-label={`删除 ${char.name}`}
          onClick={onDelete}
          className="p-1 text-muted-foreground hover:text-red-400 transition-colors"
        >
          <Trash2 size={15} />
        </button>
      </div>
      {char.sections?.length ? (
        <div className="space-y-5">
          {char.sections.map((section, index) => (
            <SectionTree key={`${section.title}-${index}`} section={section} path={[index]} onEdit={onEdit} onRevise={onRevise} />
          ))}
        </div>
      ) : (
        <LeafCard
          section={{ title: "简介", content: char.summary || "（暂无内容）" }}
          onEdit={() => onEdit({ title: "简介", content: char.content || "" }, [])}
          onRevise={() => onRevise({ title: "简介", content: char.content || "" }, [])}
        />
      )}
    </section>
  );
}

export function CharactersView({ bookId, onRunningChange }: Props) {
  const [chars, setChars] = useState<Character[]>([]);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState<EditingCharacter | null>(null);
  const [showNew, setShowNew] = useState(false);
  const [newForm, setNewForm] = useState({ name: "", identity: "", content: "" });
  const [saving, setSaving] = useState(false);
  const { toast } = useToast();

  const load = useCallback(async () => {
    try {
      setChars(await listCharacters(bookId));
    } finally {
      setLoading(false);
    }
  }, [bookId]);

  useEffect(() => { load(); }, [load]);

  const openEdit = (char: Character, section: CharacterSection, path: number[]) => {
    const fields = (section.fields || []).map((field) => ({ ...field }));
    setEditing({
      charId: char.id,
      name: char.name,
      path,
      title: section.title,
      fields,
      content: section.content || "",
      table: fields.length === 0
        ? parseMarkdownTable(section.content || "")
        : fields.length === 1 ? parseMarkdownTable(fields[0].value || "") : null,
      sections: char.sections || [],
      wholeCharacter: path.length === 0,
    });
  };

  const save = async () => {
    if (!editing) return;
    setSaving(true);
    try {
      let content = editing.table ? serializeMarkdownTable(editing.table) : editing.content;
      if (!editing.wholeCharacter) {
        const fields = editing.table && editing.fields.length === 1
          ? [{ ...editing.fields[0], value: content }]
          : editing.fields;
        const sections = updateSectionAtPath(editing.sections, editing.path, (section) => (
          fields.length > 0
            ? { ...section, fields: fields.map((field) => ({ ...field })) }
            : { ...section, content }
        ));
        content = serializeCharacterSections(sections);
      }
      await updateCharacter(bookId, editing.charId, { content });
      toast({ title: "已保存", description: `${editing.title}已更新` });
      setEditing(null);
      await load();
    } finally {
      setSaving(false);
    }
  };

  const saveNew = async () => {
    if (!newForm.name.trim()) return;
    setSaving(true);
    try {
      await createCharacter(bookId, newForm);
      toast({ title: "已创建" });
      setShowNew(false);
      setNewForm({ name: "", identity: "", content: "" });
      await load();
    } finally {
      setSaving(false);
    }
  };

  const remove = async (c: Character) => {
    await deleteCharacter(bookId, c.id);
    toast({ title: "已删除" });
    await load();
  };

  if (loading) return <div className="flex justify-center py-16"><Loader2 className="w-6 h-6 animate-spin text-muted-foreground" /></div>;

  return (
    <div className="space-y-6">
      <PipelineRunner
        bookId={bookId}
        stage="characters"
        stageLabel="角色"
        placeholder="输入角色修改要求（如：补充主角的成长弧线；新增配角）…"
        onDone={load}
        onRunningChange={onRunningChange}
        hasData={chars.length > 0}
      />

      <div className="flex items-center justify-between">
        <p className="text-xs text-muted-foreground">角色设定按标题层级展开</p>
        <Button type="button" size="sm" variant="outline" onClick={() => setShowNew(true)}>
          <Plus className="w-4 h-4 mr-1" />新建角色
        </Button>
      </div>

      {chars.length === 0 ? (
        <p className="text-sm text-muted-foreground text-center py-8">还没有角色，用上方卡片生成，或手动新建</p>
      ) : (
        <div className="space-y-6">
          {chars.map((c) => (
            <CharacterBlock
              key={c.id}
              char={c}
              onEdit={(section, path) => openEdit(c, section, path)}
              onDelete={() => remove(c)}
              onRevise={(section, path) => <RevisionButton
                bookId={bookId} stage="characters" onDone={load} onRunningChange={onRunningChange}
                target={{
                  source_id: c.id,
                  logical_role: "character_profiles",
                  section_path: [c.name, ...path.map((index) => String(index)), section.title],
                  title: `${c.name} · ${section.title}`,
                  content: section.fields?.length
                    ? section.fields.map((field) => `${field.label}：${field.value}`).join("\n")
                    : section.content || "",
                }}
              />}
            />
          ))}
        </div>
      )}

      {/* 编辑单张角色卡片 */}
      {editing && (
        <Dialog open onOpenChange={(open) => !open && setEditing(null)}>
          <DialogContent>
            <DialogHeader><DialogTitle>编辑 · {editing.name} / {editing.title}</DialogTitle></DialogHeader>
            <div className="space-y-3 max-h-[60vh] overflow-y-auto pr-1">
              {editing.table ? (
                <div className="overflow-x-auto rounded border border-border/50">
                  <table className="w-full min-w-[720px] table-fixed text-xs">
                    <thead>
                      <tr>
                        {editing.table.headers.map((header, columnIndex) => (
                          <th key={columnIndex} className="border-b border-r border-border/40 p-2 last:border-r-0">
                            <Input
                              value={header}
                              aria-label={`第 ${columnIndex + 1} 列标题`}
                              onChange={(e) => {
                                if (!editing.table) return;
                                const headers = [...editing.table.headers];
                                headers[columnIndex] = e.target.value;
                                setEditing({ ...editing, table: { ...editing.table, headers } });
                              }}
                            />
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {editing.table.rows.map((row, rowIndex) => (
                        <tr key={rowIndex} className="border-b border-border/30 last:border-b-0">
                          {row.map((cell, columnIndex) => (
                            <td key={columnIndex} className="border-r border-border/30 p-2 align-top last:border-r-0">
                              <Textarea
                                rows={3}
                                value={cell}
                                aria-label={`第 ${rowIndex + 1} 行第 ${columnIndex + 1} 列`}
                                onChange={(e) => {
                                  if (!editing.table) return;
                                  const rows = editing.table.rows.map((currentRow) => [...currentRow]);
                                  rows[rowIndex][columnIndex] = e.target.value;
                                  setEditing({ ...editing, table: { ...editing.table, rows } });
                                }}
                              />
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : editing.fields.length > 0 ? editing.fields.map((f, i) => (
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
                  <Label htmlFor="character-card-content">内容</Label>
                  <Textarea
                    id="character-card-content"
                    rows={Math.min(16, Math.max(5, editing.content.split("\n").length + 2))}
                    value={editing.content}
                    onChange={(e) => setEditing({ ...editing, content: e.target.value })}
                  />
                </div>
              )}
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setEditing(null)}>取消</Button>
              <Button type="button" onClick={save} disabled={saving}>
                {saving ? <Loader2 className="w-4 h-4 animate-spin mr-1" /> : null}保存
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}

      {/* 新建角色 */}
      {showNew && (
        <Dialog open onOpenChange={(open) => !open && setShowNew(false)}>
          <DialogContent>
            <DialogHeader><DialogTitle>新建角色</DialogTitle></DialogHeader>
            <div className="space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1">
                  <Label htmlFor="ch-name">姓名 <span className="text-red-400">*</span></Label>
                  <Input id="ch-name" value={newForm.name} onChange={(e) => setNewForm({ ...newForm, name: e.target.value })} />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="ch-id">身份</Label>
                  <Input id="ch-id" value={newForm.identity} onChange={(e) => setNewForm({ ...newForm, identity: e.target.value })} placeholder="主角 / 配角 / 反派…" />
                </div>
              </div>
              <div className="space-y-1">
                <Label htmlFor="ch-content">设定内容</Label>
                <Textarea id="ch-content" rows={8} value={newForm.content} onChange={(e) => setNewForm({ ...newForm, content: e.target.value })} placeholder={"身份：\n简介：\n性格：\n金手指或能力：\n目标与动机：\n重要关系："} />
              </div>
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setShowNew(false)}>取消</Button>
              <Button type="button" onClick={saveNew} disabled={saving || !newForm.name.trim()}>
                {saving ? <Loader2 className="w-4 h-4 animate-spin mr-1" /> : null}创建
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </div>
  );
}
