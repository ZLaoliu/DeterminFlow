export interface EditableContentSection {
  title: string;
  content: string;
  fields?: { label: string; value: string }[];
  children?: EditableContentSection[];
}

export interface MarkdownTableData {
  headers: string[];
  rows: string[][];
}

function splitTableRow(line: string): string[] {
  return line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((cell) => cell.trim());
}

export function parseMarkdownTable(content: string): MarkdownTableData | null {
  const lines = content.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  if (lines.some((line) => line.includes("\t"))) {
    const cells = lines.map((line) => line.split("\t").map((cell) => cell.trim()));
    const width = Math.max(...cells.map((row) => row.length));
    if (width >= 2) {
      const normalized = cells.map((row) => [...row, ...Array(width - row.length).fill("")]);
      if (normalized.length === 1) {
        return { headers: normalized[0].map((_, index) => `列${index + 1}`), rows: normalized };
      }
      return { headers: normalized[0], rows: normalized.slice(1) };
    }
  }
  if (lines.length < 2 || !lines[0].includes("|") || !lines[1].includes("|")) return null;

  const headers = splitTableRow(lines[0]);
  const separator = splitTableRow(lines[1]);
  if (
    headers.length === 0
    || separator.length !== headers.length
    || !separator.every((cell) => /^:?-{3,}:?$/.test(cell))
  ) return null;

  const rows = lines.slice(2).map(splitTableRow).filter((row) => row.length === headers.length);
  return { headers, rows };
}

export function serializeMarkdownTable(table: MarkdownTableData): string {
  const row = (cells: string[]) => `| ${cells.join(" | ")} |`;
  return [row(table.headers), row(table.headers.map(() => "---")), ...table.rows.map(row)].join("\n");
}

export function updateSectionAtPath<T extends EditableContentSection>(
  sections: T[],
  path: number[],
  update: (section: T) => T,
): T[] {
  if (path.length === 0) return sections;
  const [targetIndex, ...rest] = path;
  return sections.map((section, index) => {
    if (index !== targetIndex) return section;
    if (rest.length === 0) return update(section);
    return {
      ...section,
      children: updateSectionAtPath((section.children || []) as T[], rest, update),
    };
  });
}

export function serializeCharacterSections(sections: EditableContentSection[]): string {
  const render = (items: EditableContentSection[], depth: number): string[] => {
    const lines: string[] = [];
    for (const item of items) {
      const children = item.children || [];
      if (children.length > 0) {
        if (item.title !== "概述") lines.push(`${"#".repeat(Math.min(6, depth + 3))} ${item.title}`);
        if (item.content.trim()) lines.push(item.content.trim());
        lines.push(...render(children, depth + 1));
      } else if (item.fields?.length) {
        lines.push(...item.fields.map((field) => `- **${field.label}**：${field.value}`));
      } else if (item.title === "概述") {
        if (item.content.trim()) lines.push(item.content.trim());
      } else {
        lines.push(`${"#".repeat(Math.min(6, depth + 3))} ${item.title}`);
        if (item.content.trim()) lines.push(item.content.trim());
      }
      if (lines.length > 0 && lines[lines.length - 1] !== "") lines.push("");
    }
    return lines;
  };
  return render(sections, 0).join("\n").trim();
}

export function serializeDocumentSections(sections: EditableContentSection[]): string {
  const render = (items: EditableContentSection[], depth: number): string[] => {
    const lines: string[] = [];
    for (const item of items) {
      const children = item.children || [];
      lines.push(`${"#".repeat(Math.min(6, depth + 2))} ${item.title}`);
      if (item.fields?.length) {
        lines.push(...item.fields.map((field) => `- **${field.label}**：${field.value}`));
      } else if (item.content.trim()) {
        lines.push(item.content.trim());
      }
      if (children.length) lines.push(...render(children, depth + 1));
      lines.push("");
    }
    return lines;
  };
  return render(sections, 0).join("\n").trim();
}
