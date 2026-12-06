function escapeHtml(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function isSafeHref(rawHref: string): boolean {
  const trimmed = rawHref.trim().replace(/&amp;/g, '&');
  if (!trimmed) return false;
  if (trimmed.startsWith('/')) return !trimmed.startsWith('//');
  return /^https?:\/\//i.test(trimmed) || /^mailto:/i.test(trimmed);
}

function formatInlineMarkdown(escapedLine: string): string {
  const codeSpans: string[] = [];

  // Protect inline code spans before bold/italic/link passes
  let text = escapedLine.replace(/`([^`\n]+?)`/g, (_match, code: string) => {
    const idx = codeSpans.length;
    codeSpans.push(`<code class="md-inline-code">${code}</code>`);
    return `\u0000IC_${idx}\u0000`;
  });

  // Markdown links: [label](url)
  text = text.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (full, label: string, url: string) => {
    if (!isSafeHref(url)) return full;
    return `<a class="md-link" href="${url}" target="_blank" rel="noopener noreferrer">${label}</a>`;
  });

  // Bold + Italic ***text***
  text = text.replace(/\*\*\*([^\n*](?:.*?[^\n*])?)\*\*\*/g, '<strong><em>$1</em></strong>');
  // Bold **text** and __text__ (supports Arabic, numbers, currency signs like $120,000)
  text = text.replace(/\*\*([^\n]+?)\*\*/g, '<strong>$1</strong>');
  text = text.replace(/__([^\n]+?)__/g, '<strong>$1</strong>');
  // Strikethrough ~~text~~
  text = text.replace(/~~([^\n]+?)~~/g, '<del>$1</del>');
  // Italic *text* (avoid matching standalone asterisks like 5 * 3 or list markers)
  text = text.replace(/(^|[\s(>])\*([^\s*](?:[^\n*]*[^\s*])?)\*(?=[\s).,!?:;<]|$)/g, '$1<em>$2</em>');

  // Restore inline code spans
  text = text.replace(/\u0000IC_(\d+)\u0000/g, (_match, idxStr: string) => {
    const idx = Number(idxStr);
    return codeSpans[idx] ?? '';
  });

  return text;
}

function parseTableRow(line: string): string[] {
  const trimmed = line.trim().replace(/^\|/, '').replace(/\|$/, '');
  return trimmed.split('|').map((cell) => cell.trim());
}

function isTableSeparator(line: string): boolean {
  const trimmed = line.trim();
  if (!trimmed.includes('|')) return false;
  const cells = parseTableRow(trimmed);
  return cells.length > 0 && cells.every((c) => /^:?-{3,}:?$/.test(c));
}

export function renderMarkdownToHtml(rawInput: string | null | undefined): string {
  const input = (rawInput ?? '').replace(/\r\n/g, '\n');
  if (!input.trim()) return '';

  const lines = input.split('\n');
  const htmlBlocks: string[] = [];

  let i = 0;
  let paragraphLines: string[] = [];

  const flushParagraph = (): void => {
    if (!paragraphLines.length) return;
    const body = paragraphLines.map((l) => formatInlineMarkdown(escapeHtml(l))).join('<br />');
    htmlBlocks.push(`<p class="md-p" dir="auto">${body}</p>`);
    paragraphLines = [];
  };

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!trimmed) {
      flushParagraph();
      i++;
      continue;
    }

    if (trimmed.startsWith('```')) {
      flushParagraph();
      const lang = trimmed.slice(3).trim();
      const codeLines: string[] = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith('```')) {
        codeLines.push(lines[i]);
        i++;
      }
      if (i < lines.length && lines[i].trim().startsWith('```')) {
        i++;
      }
      const langBadge = lang
        ? `<span class="md-code-lang">${escapeHtml(lang)}</span>`
        : '';
      htmlBlocks.push(
        `<div class="md-code-block">${langBadge}<pre class="md-pre"><code>${escapeHtml(codeLines.join('\n'))}</code></pre></div>`
      );
      continue;
    }

    if (/^(?:-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
      flushParagraph();
      htmlBlocks.push('<hr class="md-hr" />');
      i++;
      continue;
    }

    const headingMatch = /^(#{1,6})\s+(.+)$/.exec(trimmed);
    if (headingMatch) {
      flushParagraph();
      const level = headingMatch[1].length;
      const content = formatInlineMarkdown(escapeHtml(headingMatch[2]));
      htmlBlocks.push(`<h${level} class="md-h md-h${level}" dir="auto">${content}</h${level}>`);
      i++;
      continue;
    }

    if (/^>\s?/.test(trimmed)) {
      flushParagraph();
      const quoteLines: string[] = [];
      while (i < lines.length && /^>\s?/.test(lines[i].trim())) {
        quoteLines.push(lines[i].trim().replace(/^>\s?/, ''));
        i++;
      }
      const quoteHtml = quoteLines.map((q) => formatInlineMarkdown(escapeHtml(q))).join('<br />');
      htmlBlocks.push(`<blockquote class="md-quote" dir="auto">${quoteHtml}</blockquote>`);
      continue;
    }

    if (trimmed.includes('|') && i + 1 < lines.length && isTableSeparator(lines[i + 1])) {
      flushParagraph();
      const headers = parseTableRow(line);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && lines[i].trim().includes('|') && !/^(?:-{3,}|\*{3,}|_{3,})$/.test(lines[i].trim())) {
        rows.push(parseTableRow(lines[i]));
        i++;
      }
      const thHtml = headers
        .map((h) => `<th>${formatInlineMarkdown(escapeHtml(h))}</th>`)
        .join('');
      const bodyRowsHtml = rows
        .map((row) => {
          const cells = headers.map((_, colIdx) => {
            const val = row[colIdx] ?? '';
            return `<td>${formatInlineMarkdown(escapeHtml(val))}</td>`;
          });
          return `<tr>${cells.join('')}</tr>`;
        })
        .join('');
      htmlBlocks.push(
        `<div class="md-table-wrap"><table class="md-table" dir="auto"><thead><tr>${thHtml}</tr></thead><tbody>${bodyRowsHtml}</tbody></table></div>`
      );
      continue;
    }

    const ulMatch = /^(\s*)([*\-+])\s+(.+)$/.exec(line);
    const olMatch = /^(\s*)(\d+)\.\s+(.+)$/.exec(line);
    if (ulMatch || olMatch) {
      flushParagraph();
      const isOrdered = Boolean(olMatch);
      const tag = isOrdered ? 'ol' : 'ul';
      const listCls = isOrdered ? 'md-ol' : 'md-ul';
      const itemsHtml: string[] = [];

      while (i < lines.length) {
        const curLine = lines[i];
        const mUl = /^(\s*)([*\-+])\s+(.+)$/.exec(curLine);
        const mOl = /^(\s*)(\d+)\.\s+(.+)$/.exec(curLine);
        const m = isOrdered ? mOl : mUl;
        if (!m) break;
        const indentSpaces = m[1].length;
        const itemText = formatInlineMarkdown(escapeHtml(m[3]));
        const nestedCls = indentSpaces >= 2 ? ' class="md-li-nested"' : '';
        itemsHtml.push(`<li${nestedCls} dir="auto">${itemText}</li>`);
        i++;
      }

      htmlBlocks.push(`<${tag} class="${listCls}">${itemsHtml.join('')}</${tag}>`);
      continue;
    }

    paragraphLines.push(line);
    i++;
  }

  flushParagraph();
  return htmlBlocks.join('');
}
