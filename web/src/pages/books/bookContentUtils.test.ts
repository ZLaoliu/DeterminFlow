import assert from "node:assert/strict";
import test from "node:test";
import {
  parseMarkdownTable,
  serializeCharacterSections,
  serializeMarkdownTable,
  updateSectionAtPath,
  type EditableContentSection,
} from "./bookContentUtils";

test("markdown relationship tables round-trip", () => {
  const source = "| 对象 | 关系 | 意义 |\n|---|---|---|\n| 姜晚 | 爱恋 | 情感锚点 |";
  const table = parseMarkdownTable(source);
  assert.deepEqual(table?.headers, ["对象", "关系", "意义"]);
  assert.deepEqual(table?.rows[0], ["姜晚", "爱恋", "情感锚点"]);
  assert.equal(
    serializeMarkdownTable(table!),
    "| 对象 | 关系 | 意义 |\n| --- | --- | --- |\n| 姜晚 | 爱恋 | 情感锚点 |",
  );
});

test("a character leaf update preserves headings, tables, and sibling fields", () => {
  const sections: EditableContentSection[] = [{
    title: "人际与弧线",
    content: "",
    children: [
      {
        title: "关系网络",
        content: "| 对象 | 关系 |\n|---|---|\n| 姜晚 | 爱恋 |",
        children: [],
      },
      {
        title: "弧线潜能",
        content: "",
        children: [
          { title: "成长方向", content: "旧值", fields: [{ label: "成长方向", value: "旧值" }] },
          { title: "关键抉择", content: "保留", fields: [{ label: "关键抉择", value: "保留" }] },
        ],
      },
    ],
  }];

  const updated = updateSectionAtPath(sections, [0, 1, 0], (section) => ({
    ...section,
    fields: [{ label: "成长方向", value: "新值" }],
  }));
  const markdown = serializeCharacterSections(updated);

  assert.match(markdown, /### 人际与弧线/);
  assert.match(markdown, /#### 关系网络/);
  assert.match(markdown, /\| 姜晚 \| 爱恋 \|/);
  assert.match(markdown, /- \*\*成长方向\*\*：新值/);
  assert.match(markdown, /- \*\*关键抉择\*\*：保留/);
});
