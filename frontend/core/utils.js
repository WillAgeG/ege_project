/* Базовые утилиты интерфейса, дат, строк и чистых преобразований данных. */
(function () {
  "use strict";

  const root = typeof globalThis !== "undefined" ? globalThis : window;
  const EGE = (root.EGE = root.EGE || {});

  const $ = (sel) => document.querySelector(sel);

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => (
      { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
    ));
  }

  function renderRenderedFileCardHTML(rawSpec, url) {
    const raw = String(rawSpec || "").trim();
    const parts = raw.split("|");
    const sizeLabel = parts.length > 1 ? parts.pop().trim() : "";
    const cleanName = (parts.join("|").trim()) || "Файл";
    const extMatch = /\.([a-z0-9]{1,8})(?:$|\?)/i.exec(cleanName) || /\.([a-z0-9]{1,8})(?:$|\?)/i.exec(String(url || ""));
    const ext = extMatch ? extMatch[1].toUpperCase() : "FILE";
    const low = ext.toLowerCase();
    let cls = "is-file";
    if (low === "pdf") cls = "is-pdf";
    else if (/^(docx?|rtf|odt)$/.test(low)) cls = "is-doc";
    else if (/^(xlsx?|csv|ods)$/.test(low)) cls = "is-xls";
    else if (/^(pptx?|odp)$/.test(low)) cls = "is-ppt";
    else if (/^(zip|rar|7z)$/.test(low)) cls = "is-zip";
    else if (/^(py|sql|js|ts|html|css|json|md|txt)$/.test(low)) cls = "is-code";
    const rawUrl = String(url || "").trim();
    const dlUrl = (rawUrl.indexOf("/api/teacher-agent/files/") === 0 && rawUrl.indexOf("?") < 0)
      ? `${rawUrl}?name=${encodeURIComponent(cleanName)}`
      : rawUrl;
    return `<a class="crs-md-file" href="${esc(dlUrl)}" target="_blank" rel="noopener" download="${esc(cleanName)}"><span class="crs-file-badge ${cls}">${esc(ext)}</span><span class="crs-md-file-meta"><b>${esc(cleanName)}</b>${sizeLabel ? `<span>${esc(sizeLabel)}</span>` : ""}</span><span class="crs-md-file-dl">Скачать</span></a>`;
  }

  function parseMdImageAltSpec(rawAlt) {
    const parts = String(rawAlt || "").split("|");
    let align = "left";
    let width = 0;
    while (parts.length > 1) {
      const tail = parts[parts.length - 1].trim().toLowerCase();
      if (!width && /^\d{2,4}$/.test(tail)) {
        width = Math.max(80, Math.min(1200, Number(tail)));
        parts.pop();
        continue;
      }
      if (align === "left" && (tail === "left" || tail === "center" || tail === "right")) {
        align = tail;
        parts.pop();
        continue;
      }
      break;
    }
    return { alt: parts.join("|").trim(), width, align };
  }

  const CODE_LANG_ALIASES = {
    py: "python", python3: "python",
    js: "javascript", jsx: "javascript", mjs: "javascript", cjs: "javascript",
    ts: "typescript", tsx: "typescript",
    "c++": "cpp", cc: "cpp", cxx: "cpp", h: "cpp", hpp: "cpp", c: "cpp",
    postgres: "sql", postgresql: "sql", mysql: "sql", sqlite: "sql",
    sh: "bash", zsh: "bash", shell: "bash",
    htm: "html", xml: "html", svg: "html",
    scss: "css", less: "css"
  };

  const CODE_LANG_LABELS = {
    python: "Python",
    sql: "SQL",
    javascript: "JavaScript",
    typescript: "TypeScript",
    cpp: "C++",
    bash: "Bash",
    html: "HTML",
    css: "CSS",
    json: "JSON",
    text: "Код"
  };

  const CODE_KW_BY_LANG = {
    python: new Set([
      "False", "None", "True", "and", "as", "assert", "async", "await", "break", "class",
      "continue", "def", "del", "elif", "else", "except", "finally", "for", "from", "global",
      "if", "import", "in", "is", "lambda", "match", "case", "nonlocal", "not", "or", "pass",
      "raise", "return", "try", "while", "with", "yield", "self"
    ]),
    javascript: new Set([
      "async", "await", "break", "case", "catch", "class", "const", "continue", "debugger",
      "default", "delete", "do", "else", "export", "extends", "false", "finally", "for",
      "from", "function", "if", "import", "in", "instanceof", "let", "new", "null", "of",
      "return", "static", "super", "switch", "this", "throw", "true", "try", "typeof",
      "undefined", "var", "void", "while", "yield"
    ]),
    typescript: new Set([
      "abstract", "as", "async", "await", "boolean", "break", "case", "catch", "class",
      "const", "continue", "default", "do", "else", "enum", "export", "extends", "false",
      "finally", "for", "from", "function", "if", "implements", "import", "in", "interface",
      "is", "keyof", "let", "namespace", "never", "new", "null", "number", "of", "private",
      "protected", "public", "readonly", "return", "static", "string", "super", "switch",
      "this", "throw", "true", "try", "type", "typeof", "undefined", "unknown", "var",
      "void", "while"
    ]),
    sql: new Set([
      "SELECT", "FROM", "WHERE", "JOIN", "INNER", "LEFT", "RIGHT", "FULL", "ON", "GROUP",
      "BY", "HAVING", "ORDER", "ASC", "DESC", "LIMIT", "OFFSET", "INSERT", "INTO", "VALUES",
      "UPDATE", "SET", "DELETE", "CREATE", "TABLE", "ALTER", "DROP", "AS", "AND", "OR", "NOT",
      "NULL", "IS", "IN", "LIKE", "ILIKE", "BETWEEN", "DISTINCT", "CASE", "WHEN", "THEN",
      "ELSE", "END", "UNION", "ALL", "EXISTS", "PRIMARY", "KEY", "FOREIGN", "REFERENCES",
      "WITH", "RECURSIVE", "RETURNING", "TRUE", "FALSE"
    ]),
    cpp: new Set([
      "alignas", "auto", "bool", "break", "case", "catch", "char", "class", "const",
      "constexpr", "continue", "default", "delete", "do", "double", "else", "enum",
      "explicit", "false", "float", "for", "friend", "if", "inline", "int", "long",
      "namespace", "new", "nullptr", "operator", "private", "protected", "public",
      "return", "short", "signed", "sizeof", "static", "struct", "switch", "template",
      "this", "throw", "true", "try", "typedef", "typename", "unsigned", "using",
      "virtual", "void", "volatile", "while", "std", "vector", "string"
    ]),
    bash: new Set([
      "if", "then", "else", "elif", "fi", "for", "in", "do", "done", "while", "case",
      "esac", "function", "return", "local", "export", "unset", "readonly", "exit", "true", "false"
    ])
  };

  const CODE_FN_BY_LANG = {
    python: new Set([
      "print", "len", "range", "int", "str", "float", "list", "dict", "set", "tuple", "bool",
      "sum", "min", "max", "abs", "sorted", "enumerate", "zip", "map", "filter", "input",
      "open", "type", "isinstance", "round", "any", "all", "pow", "ord", "chr", "bin", "hex"
    ]),
    javascript: new Set([
      "console", "log", "warn", "error", "Array", "Object", "String", "Number", "Boolean",
      "Math", "JSON", "Promise", "fetch", "parseInt", "parseFloat", "setTimeout", "map",
      "filter", "reduce", "forEach", "find", "includes"
    ]),
    sql: new Set([
      "COUNT", "SUM", "AVG", "MIN", "MAX", "COALESCE", "NULLIF", "LOWER", "UPPER", "TRIM",
      "LENGTH", "SUBSTRING", "DATE", "NOW", "EXTRACT", "CAST", "ROUND", "ROW_NUMBER",
      "RANK", "DENSE_RANK", "OVER", "PARTITION"
    ])
  };

  function detectCodeLang(codeText, explicitLang) {
    const raw = String(explicitLang || "").trim().toLowerCase().replace(/^language-/, "");
    if (raw) return CODE_LANG_ALIASES[raw] || (CODE_LANG_LABELS[raw] ? raw : raw);
    const src = String(codeText || "");
    const trimmed = src.trim();
    if (!trimmed) return "text";
    if (/^\s*\{[\s\S]*\}\s*$|^\s*\[[\s\S]*\]\s*$/.test(trimmed) && /"[^"]+"\s*:/.test(trimmed)) return "json";
    if (/^#include\s*<|std::|cout\s*<<|cin\s*>>|int\s+main\s*\(/.test(trimmed)) return "cpp";
    if (/^\s*(SELECT|INSERT\s+INTO|UPDATE\s+\S+\s+SET|DELETE\s+FROM|CREATE\s+TABLE|WITH\s+\w+\s+AS)\b/im.test(trimmed)) return "sql";
    if (/^\s*(def\s+\w+\s*\(|class\s+\w+|from\s+\w+\s+import|import\s+\w+|print\s*\(|elif\b|if\s+__name__\s*==)/m.test(trimmed)) return "python";
    if (/\b(const|let|var|function|console\.log|export\s+default|import\s+.*from)\b|=>/.test(trimmed)) {
      return /\b(interface|type\s+\w+\s*=|:\s*(string|number|boolean|unknown))\b/.test(trimmed) ? "typescript" : "javascript";
    }
    if (/^\s*<[a-zA-Z!/?][^>]*>/.test(trimmed)) return "html";
    if (/^\s*[.#@]?[a-zA-Z_-][\w\s.,:>#-]*\{[\s\S]*:[\s\S]*;\s*\}/m.test(trimmed)) return "css";
    if (/^\s*(#!\/bin\/(ba)?sh|sudo\s+|cd\s+|ls\s+|echo\s+|export\s+\w+=)/m.test(trimmed)) return "bash";
    return "text";
  }

  const _HL_TAG_RE = /<\/?([a-zA-Z][a-zA-Z0-9:-]*)/y;
  const _HL_NUM_RE = /(?:0[xXbBoO][0-9a-fA-F_]+|[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)/y;
  const _HL_ID_RE = /[A-Za-z_$@][A-Za-z0-9_$-]*/y;

  function highlightCodeHTML(rawCode, lang) {
    const src = String(rawCode == null ? "" : rawCode);
    if (!src) return "";
    const normLang = detectCodeLang(src, lang);
    const kwSet = CODE_KW_BY_LANG[normLang] || CODE_KW_BY_LANG.javascript;
    const fnSet = CODE_FN_BY_LANG[normLang] || new Set();
    const isPy = normLang === "python" || normLang === "bash";
    const isSql = normLang === "sql";
    const isCss = normLang === "css";
    const isHtml = normLang === "html";
    let out = "";
    let i = 0;
    const n = src.length;

    while (i < n) {
      const ch = src[i];
      const next = i + 1 < n ? src[i + 1] : "";

      if (isHtml && ch === "<") {
        if (src.startsWith("<!--", i)) {
          const end = src.indexOf("-->", i + 4);
          const closeIdx = end === -1 ? n : end + 3;
          out += `<span class="hl-cm">${esc(src.slice(i, closeIdx))}</span>`;
          i = closeIdx;
          continue;
        }
        _HL_TAG_RE.lastIndex = i;
        const tagMatch = _HL_TAG_RE.exec(src);
        if (tagMatch) {
          out += `${esc(src.slice(i, i + (src[i + 1] === "/" ? 2 : 1)))}<span class="hl-kw">${esc(tagMatch[1])}</span>`;
          i += (src[i + 1] === "/" ? 2 : 1) + tagMatch[1].length;
          continue;
        }
      }

      if ((isPy && ch === "#") || (!isPy && !isSql && ch === "/" && next === "/") || (isSql && ch === "-" && next === "-")) {
        const nl = src.indexOf("\n", i);
        const end = nl === -1 ? n : nl;
        out += `<span class="hl-cm">${esc(src.slice(i, end))}</span>`;
        i = end;
        continue;
      }

      if (!isPy && ch === "/" && next === "*") {
        const end = src.indexOf("*/", i + 2);
        const closeIdx = end === -1 ? n : end + 2;
        out += `<span class="hl-cm">${esc(src.slice(i, closeIdx))}</span>`;
        i = closeIdx;
        continue;
      }

      if (ch === '"' || ch === "'" || ch === "`") {
        const triple = isPy && (ch === '"' || ch === "'") && src[i + 1] === ch && src[i + 2] === ch;
        let j = i + (triple ? 3 : 1);
        while (j < n) {
          if (src[j] === "\\") {
            j += 2;
            continue;
          }
          if (triple) {
            if (src[j] === ch && src[j + 1] === ch && src[j + 2] === ch) {
              j += 3;
              break;
            }
          } else if (src[j] === ch || src[j] === "\n") {
            if (src[j] === ch) j += 1;
            break;
          }
          j += 1;
        }
        out += `<span class="hl-str">${esc(src.slice(i, j))}</span>`;
        i = j;
        continue;
      }

      if (ch >= "0" && ch <= "9") {
        const prev = i > 0 ? src[i - 1] : "";
        if (!/[A-Za-z0-9_$]/.test(prev)) {
          _HL_NUM_RE.lastIndex = i;
          const numMatch = _HL_NUM_RE.exec(src);
          if (numMatch) {
            out += `<span class="hl-num">${esc(numMatch[0])}</span>`;
            i += numMatch[0].length;
            continue;
          }
        }
      }

      if ((ch >= "A" && ch <= "Z") || (ch >= "a" && ch <= "z") || ch === "_" || ch === "$" || ch === "@") {
        _HL_ID_RE.lastIndex = i;
        const idMatch = _HL_ID_RE.exec(src);
        if (idMatch) {
          const word = idMatch[0];
          const upper = isSql ? word.toUpperCase() : word;
          let k = i + word.length;
          while (k < n && (src[k] === " " || src[k] === "\t")) k++;
          const isCall = src[k] === "(";
          if (isPy && word.length === 1 && (word === "f" || word === "r" || word === "b" || word === "u") && (src[i + 1] === '"' || src[i + 1] === "'")) {
            out += `<span class="hl-kw">${esc(word)}</span>`;
          } else if (isCss && src[k] === ":") {
            out += `<span class="hl-kw">${esc(word)}</span>`;
          } else if (normLang !== "text" && kwSet && kwSet.has(upper)) {
            out += `<span class="hl-kw">${esc(word)}</span>`;
          } else if (fnSet.has(upper) || (isCall && !isHtml && !isCss)) {
            out += `<span class="hl-fn">${esc(word)}</span>`;
          } else {
            out += esc(word);
          }
          i += word.length;
          continue;
        }
      }

      out += esc(ch);
      i += 1;
    }
    return out;
  }

  function formatCodeLangLabel(lang) {
    const key = String(lang || "text").toLowerCase();
    return CODE_LANG_LABELS[key] || (key === "text" ? "Код" : key.toUpperCase());
  }

  function rich(s) {
    const codeSpans = [];
    let txt = esc(s == null ? "" : s).replace(/`([^`\n]+?)`/g, (_, inner) => {
      const idx = codeSpans.length;
      codeSpans.push(`<code>${inner}</code>`);
      return `\u0000MDCD${idx}E\u0000`;
    });
    txt = txt
      .replace(/^ +/gm, (m) => "&nbsp;".repeat(m.length))
      .replace(/ {2,}/g, (m) => " " + "&nbsp;".repeat(m.length - 1))
      .replace(/\[file:([^\]\n]+)\]\((https?:\/\/[^\s)]+|\/[^\s)]+)\)/g, (_, rawSpec, url) => renderRenderedFileCardHTML(rawSpec, url))
      .replace(/!\[([^\]\n]*)\]\((https?:\/\/[^\s)]+|\/[^\s)]+|data:image\/(?:png|jpeg|jpg|webp|gif);base64,[A-Za-z0-9+/=]+)\)/g, (_, rawAlt, src) => {
        const spec = parseMdImageAltSpec(rawAlt || "");
        return `<img class="crs-md-img" src="${src}" alt="${spec.alt}"${spec.width ? ` style="width:${spec.width}px;max-width:100%"` : ""} loading="lazy">`;
      })
      .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+|\/[^\s)]+)\)/g, '<a class="crs-md-link" href="$2" target="_blank" rel="noopener">$1</a>')
      .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")
      .replace(/\+\+([^\s+](?:[\s\S]*?[^\s+])?)\+\+/g, "<u>$1</u>")
      .replace(/~~([^\s~](?:[\s\S]*?[^\s~])?)~~/g, "<s>$1</s>")
      .replace(/(^|[^*])\*([^*\s](?:[^*\n]*?[^*\s])?)\*(?!\*)/g, "$1<i>$2</i>")
      .replace(/\{c:(red|orange|green|blue|violet|muted)\}([\s\S]+?)\{\/c\}/g, '<span class="md-c md-c-$1">$2</span>')
      .replace(/\{bg:(yellow|green|blue|pink|violet)\}([\s\S]+?)\{\/bg\}/g, '<mark class="md-bg md-bg-$1">$2</mark>');
    return txt.replace(/\u0000MDCD(\d+)E\u0000/g, (_, idx) => codeSpans[Number(idx)] || "");
  }

  function splitMdTableRow(line) {
    let raw = String(line || "").trim();
    if (raw.startsWith("|")) raw = raw.slice(1);
    if (raw.endsWith("|")) raw = raw.slice(0, -1);
    return raw.split("|").map((c) => c.trim());
  }

  function isMdTableSep(line) {
    return /^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?$/.test(String(line || "").trim());
  }

  function richBlocks(rawText) {
    const src = String(rawText == null ? "" : rawText).replace(/\r\n?/g, "\n").trim();
    if (!src) return "";
    const lines = src.split("\n");
    const out = [];
    let i = 0;
    while (i < lines.length) {
      const line = lines[i];
      const trimmed = line.trim();
      if (!trimmed) {
        let blankCount = 0;
        while (i < lines.length && !lines[i].trim()) {
          blankCount++;
          i++;
        }
        if (out.length > 0 && i < lines.length && blankCount > 1) {
          for (let b = 1; b < blankCount; b++) {
            out.push('<div class="crs-md-spacer" aria-hidden="true"></div>');
          }
        }
        continue;
      }

      if (/^```/.test(trimmed)) {
        const explicitLang = trimmed.slice(3).trim().split(/\s+/)[0] || "";
        const codeLines = [];
        i++;
        while (i < lines.length && !/^```\s*$/.test(lines[i].trim())) {
          codeLines.push(lines[i]);
          i++;
        }
        if (i < lines.length && /^```\s*$/.test(lines[i].trim())) i++;
        const rawCode = codeLines.join("\n");
        const detectedLang = detectCodeLang(rawCode, explicitLang);
        const langLabel = formatCodeLangLabel(detectedLang);
        const hlCode = highlightCodeHTML(rawCode, detectedLang);
        out.push(
          `<div class="cb-md-codeblock" data-code-lang="${esc(detectedLang)}">` +
            `<div class="cb-code-head">` +
              `<span class="cb-code-lang">${esc(langLabel)}</span>` +
              `<button type="button" class="cb-code-copy-btn" data-md-code-copy="1">Скопировать</button>` +
            `</div>` +
            `<pre class="cb-prev-code"><code>${hlCode}</code></pre>` +
          `</div>`
        );
        continue;
      }

      if (trimmed.includes("|") && i + 1 < lines.length && isMdTableSep(lines[i + 1])) {
        const headers = splitMdTableRow(trimmed);
        i += 2;
        const rows = [];
        while (i < lines.length && lines[i].trim() && lines[i].includes("|")) {
          rows.push(splitMdTableRow(lines[i]));
          i++;
        }
        out.push(
          `<div class="qtbl-wrap"><table class="qtbl"><thead><tr>${headers.map((h) => `<th>${rich(h)}</th>`).join("")}</tr></thead><tbody>${rows.map((row) => `<tr>${headers.map((_, ci) => `<td>${rich(row[ci] || "")}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`
        );
        continue;
      }

      const hMatch = /^(#{1,6})\s+(.+)$/.exec(trimmed);
      if (hMatch) {
        const lvl = hMatch[1].length;
        out.push(`<h4 class="crs-md-h is-h${lvl}" data-md-h-lvl="${lvl}"><button type="button" class="crs-md-fold-btn" data-md-fold-rendered="1" aria-expanded="true" aria-label="Свернуть или развернуть раздел"><svg viewBox="0 0 12 12" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 4.5 6 7.5 9 4.5"/></svg></button><span class="crs-md-h-txt">${rich(hMatch[2])}</span></h4>`);
        i++;
        continue;
      }

      if (/^>\s?/.test(trimmed)) {
        const qLines = [];
        while (i < lines.length && /^>\s?/.test(lines[i].trim())) {
          qLines.push(lines[i].trim().replace(/^>\s?/, ""));
          i++;
        }
        out.push(`<blockquote class="crs-md-quote"><p>${qLines.map((l) => rich(l)).join("<br>")}</p></blockquote>`);
        continue;
      }

      const imgMatch = /^!\[([^\]\n]*)\]\((https?:\/\/[^\s)]+|\/[^\s)]+|data:image\/(?:png|jpeg|jpg|webp|gif);base64,[A-Za-z0-9+/=]+)\)$/.exec(trimmed);
      if (imgMatch) {
        const spec = parseMdImageAltSpec(imgMatch[1] || "");
        const alignCls = spec.align === "center" ? " is-align-center" : (spec.align === "right" ? " is-align-right" : "");
        out.push(`<figure class="crs-md-fig${alignCls}"${spec.width ? ` style="width:${spec.width}px;max-width:100%"` : ""}><img class="crs-md-img" src="${esc(imgMatch[2])}" alt="${esc(spec.alt)}" loading="lazy"></figure>`);
        i++;
        continue;
      }

      const fileMatch = /^\[file:([^\]\n]+)\]\((https?:\/\/[^\s)]+|\/[^\s)]+)\)$/.exec(trimmed);
      if (fileMatch) {
        out.push(renderRenderedFileCardHTML(fileMatch[1], fileMatch[2]));
        i++;
        continue;
      }

      if (/^(?:-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
        out.push('<hr class="crs-md-hr">');
        i++;
        continue;
      }

      if (/^(?:[-•]|\*(?!\*))\s+/.test(trimmed)) {
        const items = [];
        while (i < lines.length && /^(?:[-•]|\*(?!\*))\s+/.test(lines[i].trim())) {
          items.push(lines[i].trim().replace(/^(?:[-•]|\*(?!\*))\s+/, ""));
          i++;
        }
        out.push(`<ul class="theory">${items.map((it) => `<li>${rich(it)}</li>`).join("")}</ul>`);
        continue;
      }

      if (/^\d+\.\s+/.test(trimmed)) {
        const items = [];
        while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
          items.push(lines[i].trim().replace(/^\d+\.\s+/, ""));
          i++;
        }
        out.push(`<ol class="crs-md-ol">${items.map((it) => `<li>${rich(it)}</li>`).join("")}</ol>`);
        continue;
      }

      const pLines = [];
      while (i < lines.length) {
        const cur = lines[i];
        const ct = cur.trim();
        if (!ct || /^```/.test(ct) || /^#{1,6}\s+/.test(ct) || /^>\s?/.test(ct) || /^(?:-{3,}|\*{3,}|_{3,})$/.test(ct) || /^(?:[-•]|\*(?!\*))\s+/.test(ct) || /^\d+\.\s+/.test(ct) || /^!\[[^\]\n]*\]\((?:https?:\/\/[^\s)]+|\/[^\s)]+|data:image\/(?:png|jpeg|jpg|webp|gif);base64,[A-Za-z0-9+/=]+)\)$/.test(ct) || /^\[file:[^\]\n]+\]\((?:https?:\/\/[^\s)]+|\/[^\s)]+)\)$/.test(ct)) break;
        if (ct.includes("|") && i + 1 < lines.length && isMdTableSep(lines[i + 1])) break;
        pLines.push(cur.replace(/[ \t]+$/, ""));
        i++;
      }
      if (pLines.length) {
        out.push(`<p class="crs-p">${pLines.map((l) => rich(l)).join("<br>")}</p>`);
      }
    }
    return out.join("");
  }

  function clone(o) {
    return o == null ? o : JSON.parse(JSON.stringify(o));
  }

  function isObj(v) {
    return !!v && typeof v === "object" && !Array.isArray(v);
  }

  // Семантика слияния объектов, совместимая с patch-обновлениями хранилища.
  function deepMerge(target, patch) {
    const out = isObj(target) ? Object.assign({}, target) : {};
    for (const k of Object.keys(patch || {})) {
      const v = patch[k];
      out[k] = isObj(v) ? deepMerge(isObj(out[k]) ? out[k] : {}, v) : v;
    }
    return out;
  }

  function pad(n) {
    return String(n).padStart(2, "0");
  }

  function isoDate(d) {
    return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate());
  }

  function todayISO() {
    return isoDate(new Date());
  }

  function parseISO(s) {
    const p = String(s).split("-").map(Number);
    return new Date(p[0], (p[1] || 1) - 1, p[2] || 1);
  }

  function addDays(iso, n) {
    const d = parseISO(iso);
    d.setDate(d.getDate() + n);
    return isoDate(d);
  }

  function daysUntil(iso) {
    return Math.round((parseISO(iso) - parseISO(todayISO())) / 86400000);
  }

  function validISO(s) {
    return /^\d{4}-\d{2}-\d{2}$/.test(String(s || ""));
  }

  const fmtLong = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "long", year: "numeric" });
  const fmtDay = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "long" });
  const fmtShort = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "short" });
  const fmtWeekday = new Intl.DateTimeFormat("ru-RU", { weekday: "long", day: "numeric", month: "long" });

  function dateLong(iso) {
    return fmtLong.format(parseISO(iso)).replace(/\s?г\.$/, "");
  }

  function dateDay(iso) {
    return parseISO(iso).getFullYear() === new Date().getFullYear()
      ? fmtDay.format(parseISO(iso))
      : dateLong(iso);
  }

  function dateShort(iso) {
    return fmtShort.format(parseISO(iso)).replace(".", "");
  }

  function plural(n, one, few, many) {
    const a = Math.abs(n) % 100, b = a % 10;
    if (a > 10 && a < 20) return many;
    if (b > 1 && b < 5) return few;
    if (b === 1) return one;
    return many;
  }

  function days(n) {
    return n + " " + plural(n, "день", "дня", "дней");
  }

  function minutesText(m) {
    m = Math.round(m || 0);
    if (m < 60) return m + " мин";
    const h = Math.floor(m / 60), r = m % 60;
    return h + " ч" + (r ? " " + r + " мин" : "");
  }

  function capitalize(s) {
    return s ? s[0].toUpperCase() + s.slice(1) : s;
  }

  function newId() {
    return Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
  }

  function range(n) {
    return Array.from({ length: n }, (_, i) => i);
  }

  function shuffle(arr) {
    const a = arr.slice();
    for (let i = a.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      const t = a[i];
      a[i] = a[j];
      a[j] = t;
    }
    return a;
  }

  function sleep(ms) {
    return new Promise((r) => setTimeout(r, ms));
  }

  function clampInt(v, lo, hi, def) {
    const n = parseInt(v, 10);
    return Number.isFinite(n) ? Math.min(hi, Math.max(lo, n)) : def;
  }

  function norm(s) {
    return String(s || "")
      .toLowerCase()
      .replace(/ё/g, "е")
      .replace(/[«»"]/g, "")
      .replace(/\s+/g, " ")
      .trim()
      .replace(/[.!]+$/, "");
  }

  function normTight(s) {
    return norm(s).replace(/,/g, ".").replace(/[\s\-–—]/g, "").replace(/%$/, "");
  }

  function parseNum(s) {
    const m = String(s == null ? "" : s).replace(/,/g, ".").replace(/−/g, "-").match(/[-+]?\d+(?:\.\d+)?/);
    return m ? parseFloat(m[0]) : null;
  }

  function byDue(a, b) {
    return (a.due || "9999") < (b.due || "9999") ? -1 : (a.due || "9999") > (b.due || "9999") ? 1 : 0;
  }

  function initials(name) {
    const s = String(name || "").trim();
    if (!s) return "В";
    const parts = s.split(/\s+/).filter(Boolean);
    return (parts.length > 1 ? parts[0][0] + parts[1][0] : s.slice(0, 2)).toUpperCase();
  }

  function scrollToEl(targetId) {
    if (!targetId || typeof document.getElementById !== "function") return;
    const node = document.getElementById(targetId);
    if (node && typeof node.scrollIntoView === "function") {
      node.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  const WEEK_DAYS_RU = [
    { dow: 1, short: "Пн", acc: "в понедельник" },
    { dow: 2, short: "Вт", acc: "во вторник" },
    { dow: 3, short: "Ср", acc: "в среду" },
    { dow: 4, short: "Чт", acc: "в четверг" },
    { dow: 5, short: "Пт", acc: "в пятницу" },
    { dow: 6, short: "Сб", acc: "в субботу" },
    { dow: 0, short: "Вс", acc: "в воскресенье" }
  ];
  const SCHED_HOURS_RU = ["10:00", "11:00", "12:00", "13:00", "14:00", "15:00", "16:00", "17:00", "18:00", "19:00", "20:00", "21:00", "22:00", "23:00"];

  function sortDows(dows) {
    const order = { 1: 0, 2: 1, 3: 2, 4: 3, 5: 4, 6: 5, 0: 6 };
    const uniq = [];
    (Array.isArray(dows) ? dows : []).forEach((x) => {
      const n = Number(x);
      if (Number.isInteger(n) && n >= 0 && n <= 6 && !uniq.includes(n)) uniq.push(n);
    });
    return uniq.sort((a, b) => (order[a] ?? 9) - (order[b] ?? 9));
  }

  function formatDaysShort(dows) {
    const sorted = sortDows(dows);
    if (!sorted.length) return "не выбрано";
    if (sorted.length === 7) return "Ежедневно (Пн–Вс)";
    return sorted.map((d) => {
      const hit = WEEK_DAYS_RU.find((x) => x.dow === d);
      return hit ? hit.short : "";
    }).filter(Boolean).join(", ");
  }

  function formatWeeklyBotPhrase(dows, hour, weekly) {
    const sorted = sortDows(dows);
    const h = String(hour || "16:00");
    if (!sorted.length) return `в ${h}${weekly !== false ? " каждую неделю" : ""}`;
    if (sorted.length === 7) return `в ${h} каждый день`;
    const first = WEEK_DAYS_RU.find((x) => x.dow === sorted[0]);
    const dayPart = sorted.length === 1
      ? (first ? first.acc : "")
      : (() => {
          const rest = sorted.slice(1).map((dow) => {
            const hit = WEEK_DAYS_RU.find((x) => x.dow === dow);
            return hit ? hit.acc.replace(/^во?\s+/i, "") : "";
          }).filter(Boolean);
          const tail = rest.pop();
          return `${first ? first.acc : ""}${rest.length ? ", " + rest.join(", ") : ""} и ${tail}`;
        })();
    return `в ${h} ${dayPart}${weekly !== false ? " каждую неделю" : ""}`.trim();
  }

  function readResizedPhotoFile(file, opts, onDone, onInvalid) {
    if (!file) return false;
    if (!file.type || file.type.indexOf("image/") !== 0) {
      if (typeof onInvalid === "function") onInvalid();
      return false;
    }
    const maxDim = (opts && opts.maxDim) || 240;
    const quality = (opts && opts.quality) || 0.84;
    const maxLen = (opts && opts.maxLen) || 350000;
    const reader = new FileReader();
    reader.onload = () => {
      const rawData = typeof reader.result === "string" ? reader.result : "";
      if (!rawData || typeof onDone !== "function") return;
      if (typeof Image === "function" && typeof document !== "undefined" && typeof document.createElement === "function") {
        const img = new Image();
        img.onload = () => {
          try {
            const scale = Math.min(1, maxDim / Math.max(img.width || maxDim, img.height || maxDim));
            const w = Math.max(1, Math.round((img.width || maxDim) * scale));
            const h = Math.max(1, Math.round((img.height || maxDim) * scale));
            const cvs = document.createElement("canvas");
            cvs.width = w;
            cvs.height = h;
            const ctx2d = cvs.getContext("2d");
            if (ctx2d) {
              ctx2d.drawImage(img, 0, 0, w, h);
              onDone(cvs.toDataURL("image/jpeg", quality));
              return;
            }
          } catch (e) { /* используем исходный dataURL */ }
          onDone(rawData.slice(0, maxLen));
        };
        img.onerror = () => onDone(rawData.slice(0, maxLen));
        img.src = rawData;
      } else {
        onDone(rawData.slice(0, maxLen));
      }
    };
    reader.readAsDataURL(file);
    return true;
  }

  EGE.utils = {
    $,
    esc,
    rich,
    richBlocks,
    clone,
    isObj,
    deepMerge,
    pad,
    isoDate,
    todayISO,
    parseISO,
    addDays,
    daysUntil,
    validISO,
    fmtLong,
    fmtDay,
    fmtShort,
    fmtWeekday,
    dateLong,
    dateDay,
    dateShort,
    plural,
    days,
    minutesText,
    capitalize,
    newId,
    range,
    shuffle,
    sleep,
    clampInt,
    norm,
    normTight,
    parseNum,
    byDue,
    initials,
    scrollToEl,
    WEEK_DAYS_RU,
    SCHED_HOURS_RU,
    sortDows,
    formatDaysShort,
    formatWeeklyBotPhrase,
    readResizedPhotoFile,
    detectCodeLang,
    highlightCodeHTML,
    formatCodeLangLabel,
    parseMdImageAltSpec
  };

  function syncRenderedHeadingFolds(container) {
    if (!container || !container.children) return;
    const nodes = Array.from(container.children || []);
    let activeFoldLevel = null;
    for (let i = 0; i < nodes.length; i++) {
      const node = nodes[i];
      if (!node || !node.classList) continue;
      const lvl = Number(node.dataset && node.dataset.mdHLvl) || 0;
      if (lvl > 0 && activeFoldLevel !== null && lvl <= activeFoldLevel) {
        activeFoldLevel = null;
      }
      const hiddenByAncestor = activeFoldLevel !== null;
      node.classList.toggle("is-folded-hidden", hiddenByAncestor);
      if (lvl > 0) {
        const isSelfFolded = Boolean(node.dataset && node.dataset.folded === "1");
        node.classList.toggle("is-folded", isSelfFolded);
        const btn = node.querySelector ? node.querySelector('[data-md-fold-rendered="1"]') : null;
        if (btn && typeof btn.setAttribute === "function") {
          btn.setAttribute("aria-expanded", isSelfFolded ? "false" : "true");
        }
        if (!hiddenByAncestor && isSelfFolded) {
          activeFoldLevel = lvl;
        }
      }
    }
  }

  function toggleRenderedHeadingFold(el) {
    const headingEl = el && el.closest ? el.closest(".crs-md-h[data-md-h-lvl]") : null;
    const container = headingEl && headingEl.parentNode;
    if (!headingEl || !container) return;
    const next = headingEl.dataset && headingEl.dataset.folded === "1" ? "0" : "1";
    if (headingEl.dataset) headingEl.dataset.folded = next;
    syncRenderedHeadingFolds(container);
  }

  if (typeof document !== "undefined" && typeof document.addEventListener === "function" && !EGE._renderedHeadingFoldBound) {
    EGE._renderedHeadingFoldBound = true;
    document.addEventListener("click", (e) => {
      const btn = e && e.target && e.target.closest ? e.target.closest('[data-md-fold-rendered="1"]') : null;
      if (!btn) return;
      e.preventDefault();
      toggleRenderedHeadingFold(btn);
    });
  }

  if (typeof document !== "undefined" && typeof document.addEventListener === "function" && !window.__EGE_UTILS_CODE_COPY_BOUND__) {
    window.__EGE_UTILS_CODE_COPY_BOUND__ = true;
    document.addEventListener("click", (e) => {
      const btn = e.target && e.target.closest ? e.target.closest('[data-md-code-copy="1"]') : null;
      if (!btn) return;
      const wrap = btn.closest(".cb-md-codeblock");
      const codeEl = wrap ? wrap.querySelector("pre code") : null;
      const codeText = codeEl ? codeEl.textContent || "" : "";
      if (!codeText) return;
      const markCopied = () => {
        btn.textContent = "Скопировано ✓";
        btn.classList.add("is-copied");
        setTimeout(() => {
          btn.textContent = "Скопировать";
          btn.classList.remove("is-copied");
        }, 1600);
      };
      if (typeof navigator !== "undefined" && navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        navigator.clipboard.writeText(codeText).then(markCopied).catch(() => {});
      } else {
        try {
          const ta = document.createElement("textarea");
          ta.value = codeText;
          ta.style.position = "fixed";
          ta.style.opacity = "0";
          document.body.appendChild(ta);
          ta.select();
          document.execCommand("copy");
          document.body.removeChild(ta);
          markCopied();
        } catch (err) {}
      }
    });
  }

  EGE.utils.toggleRenderedHeadingFold = toggleRenderedHeadingFold;
})();
