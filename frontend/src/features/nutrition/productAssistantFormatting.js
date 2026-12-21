const LIST_ITEM = /^\s*([-*•])\s+(.+)$/;
const ORDERED_ITEM = /^\s*\d+[.)]\s+(.+)$/;
const INLINE_MARKUP = /(\*\*[^*\n]+\*\*|__[^_\n]+__|\*[^*\n]+\*|_[^_\n]+_|`[^`\n]+`)/g;

export function parseAssistantInline(value) {
  const text = typeof value === "string" ? value : "";
  const tokens = [];
  let cursor = 0;
  for (const match of text.matchAll(INLINE_MARKUP)) {
    const start = match.index ?? 0;
    if (start > cursor) tokens.push({ type: "text", text: text.slice(cursor, start) });
    const source = match[0];
    const isStrong = source.startsWith("**") || source.startsWith("__");
    const isCode = source.startsWith("`");
    tokens.push({
      type: isStrong ? "strong" : isCode ? "code" : "emphasis",
      text: source.slice(isStrong ? 2 : 1, isStrong ? -2 : -1),
    });
    cursor = start + source.length;
  }
  if (cursor < text.length) tokens.push({ type: "text", text: text.slice(cursor) });
  return tokens.length ? tokens : [{ type: "text", text }];
}

export function parseAssistantAnswer(value) {
  const text = typeof value === "string" ? value.replace(/\r\n?/g, "\n").trim() : "";
  if (!text) return [{ type: "paragraph", text: "No answer is available for this question." }];

  const blocks = [];
  let paragraph = [];
  let list = null;
  const flushParagraph = () => {
    if (!paragraph.length) return;
    blocks.push({ type: "paragraph", text: paragraph.join(" ").trim() });
    paragraph = [];
  };
  const flushList = () => {
    if (!list) return;
    blocks.push(list);
    list = null;
  };

  for (const line of text.split("\n")) {
    const bullet = line.match(LIST_ITEM);
    const ordered = line.match(ORDERED_ITEM);
    if (bullet || ordered) {
      flushParagraph();
      const isOrdered = Boolean(ordered);
      if (list && list.ordered !== isOrdered) flushList();
      list ??= { type: "list", ordered: isOrdered, items: [] };
      list.items.push((ordered?.[1] ?? bullet?.[2] ?? "").trim());
    } else if (!line.trim()) {
      flushParagraph();
      flushList();
    } else {
      flushList();
      paragraph.push(line.trim());
    }
  }
  flushParagraph();
  flushList();
  return blocks;
}
