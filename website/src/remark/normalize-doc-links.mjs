import fs from "node:fs";
import path from "node:path";
import {
  createSlugger,
  parseMarkdownHeadingId,
} from "@docusaurus/utils";

const zhHansAnchorMap = JSON.parse(
  fs.readFileSync(new URL("./zh-Hans-anchor-map.json", import.meta.url), "utf8"),
);

function findContentRoot(filePath) {
  let current = path.dirname(path.resolve(filePath));
  while (true) {
    const base = path.basename(current);
    const parent = path.dirname(current);
    if (base === "docs" || (
      base === "current" &&
      path.basename(parent) === "docusaurus-plugin-content-docs"
    )) {
      return current;
    }
    if (parent === current) {
      return null;
    }
    current = parent;
  }
}

export function normalizeDocLink(url, filePath) {
  if (
    typeof url !== "string" ||
    url === "" ||
    url.startsWith("#") ||
    url.startsWith("pathname://") ||
    /^[a-z][a-z0-9+.-]*:/i.test(url) ||
    url.startsWith("//")
  ) {
    return url;
  }

  const match = url.match(/^([^?#]+)([?#].*)?$/);
  if (!match) {
    return url;
  }
  const [, pathname, suffix = ""] = match;

  if (pathname === "/docs" || pathname.startsWith("/docs/")) {
    const route = pathname.slice("/docs".length) || "/";
    return `${route}${suffix}`;
  }

  if (!/\.mdx?$/i.test(pathname)) {
    return url;
  }

  const contentRoot = findContentRoot(filePath);
  if (!contentRoot) {
    return url;
  }
  const target = path.resolve(path.dirname(filePath), pathname);
  let relative = path.relative(contentRoot, target);
  if (relative === "" || relative === ".." || relative.startsWith(`..${path.sep}`)) {
    return url;
  }

  relative = relative
    .split(path.sep)
    .join("/")
    .replace(/\.mdx?$/i, "")
    .replace(/(?:^|\/)index$/, "");
  return `/${relative}${suffix}`;
}

function findTargetFile(contentRoot, routePath) {
  const relative = routePath.replace(/^\/+|\/+$/g, "");
  const base = path.resolve(contentRoot, relative);
  for (const candidate of [
    `${base}.md`,
    `${base}.mdx`,
    path.join(base, "index.md"),
    path.join(base, "index.mdx"),
  ]) {
    if (fs.existsSync(candidate)) {
      return candidate;
    }
  }
  return null;
}

function englishContentRoot(localizedRoot) {
  let current = localizedRoot;
  while (path.dirname(current) !== current) {
    if (path.basename(current) === "i18n") {
      return path.join(path.dirname(current), "docs");
    }
    current = path.dirname(current);
  }
  return null;
}

function localizedContentRoot(filePath) {
  const sourceRoot = findContentRoot(filePath);
  if (!sourceRoot) {
    return null;
  }
  if (path.basename(sourceRoot) === "current") {
    return sourceRoot;
  }
  const locale = process.env.DOCUSAURUS_CURRENT_LOCALE;
  if (!locale || locale === "en" || path.basename(sourceRoot) !== "docs") {
    return sourceRoot;
  }
  return path.join(
    path.dirname(sourceRoot),
    "i18n",
    locale,
    "docusaurus-plugin-content-docs",
    "current",
  );
}

function routeForFile(filePath) {
  const sourceRoot = findContentRoot(filePath);
  if (!sourceRoot) {
    return null;
  }
  let relative = path.relative(sourceRoot, filePath).split(path.sep).join("/");
  relative = relative
    .replace(/\.mdx?$/i, "")
    .replace(/(?:^|\/)index$/, "");
  return `/${relative}`;
}

function localeForContentRoot(contentRoot) {
  if (path.basename(contentRoot) !== "current") {
    return null;
  }
  const pluginRoot = path.dirname(contentRoot);
  if (path.basename(pluginRoot) !== "docusaurus-plugin-content-docs") {
    return null;
  }
  return path.basename(path.dirname(pluginRoot));
}

function parseHeadingIdAnySyntax(text) {
  const classic = parseMarkdownHeadingId(text, "classic");
  return classic.id
    ? classic
    : parseMarkdownHeadingId(text, "mdx-comment");
}

function headingsForFile(filePath) {
  const lines = fs.readFileSync(filePath, "utf8").split("\n");
  const entries = [];
  let fence = null;
  for (const line of lines) {
    const marker = line.trimStart().match(/^(`{3,}|~{3,})/);
    if (marker) {
      const kind = marker[1][0];
      fence = fence === kind ? null : (fence ?? kind);
      continue;
    }
    if (fence) {
      continue;
    }
    const match = line.match(/^(#{1,6})(?!#)\s+(.+?)\s*$/);
    if (!match) {
      continue;
    }
    const parsed = parseHeadingIdAnySyntax(match[2]);
    entries.push({
      depth: match[1].length,
      text: parsed.text,
      explicitId: parsed.id,
    });
  }

  const slugger = createSlugger();
  for (const entry of entries) {
    if (entry.explicitId) {
      slugger.slug(entry.explicitId);
    }
  }
  return entries.map((entry) => {
    const headingText = entry.text
      .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
      .trim();
    return {
      depth: entry.depth,
      id: entry.explicitId ?? slugger.slug(headingText),
      isAddressable: entry.depth > 1 || Boolean(entry.explicitId),
      text: headingText,
    };
  });
}

function comparableText(text) {
  return text
    .normalize("NFKC")
    .replace(/<[^>]+>/g, "")
    .replace(/[`*_~[\](){}/\\:：,.，。!?！？\s-]/g, "")
    .toLocaleLowerCase();
}

function nodeText(node) {
  if (!node || typeof node !== "object") {
    return "";
  }
  if (typeof node.value === "string") {
    return node.value;
  }
  if (Array.isArray(node.children)) {
    return node.children.map(nodeText).join("");
  }
  return "";
}

export function localizeDocAnchor(url, filePath, label) {
  const contentRoot = localizedContentRoot(filePath);
  if (!contentRoot || path.basename(contentRoot) !== "current") {
    return url;
  }
  if (url.startsWith("pathname://")) {
    return url;
  }

  const match = url.match(/^([^?#]*)(\?[^#]*)?#(.+)$/);
  if (!match) {
    return url;
  }
  const [, rawRoutePath, query = "", encodedAnchor] = match;
  const sourceRoute = routeForFile(filePath);
  if (!sourceRoute) {
    return url;
  }
  const routePath = rawRoutePath === ""
    ? sourceRoute
    : rawRoutePath.startsWith("/")
      ? rawRoutePath
      : path.posix.normalize(
          path.posix.join(path.posix.dirname(sourceRoute), rawRoutePath),
        );
  let anchor = encodedAnchor;
  try {
    anchor = decodeURIComponent(encodedAnchor);
  } catch {
    // Keep malformed percent escapes visible to Docusaurus's own validator.
  }

  const localizedTarget = findTargetFile(contentRoot, routePath);
  if (!localizedTarget) {
    return url;
  }
  const localizedHeadings = headingsForFile(localizedTarget);
  if (localizedHeadings.some(
    (heading) => heading.isAddressable && heading.id === anchor,
  )) {
    return url;
  }

  const englishRoot = englishContentRoot(contentRoot);
  const englishTarget = englishRoot && findTargetFile(englishRoot, routePath);
  const englishHeading = englishTarget
    ? headingsForFile(englishTarget).find((heading) => heading.id === anchor)
    : null;
  const mappedAnchor = localeForContentRoot(contentRoot) === "zh-Hans"
    ? zhHansAnchorMap[`${routePath}#${anchor}`]
    : null;
  if (mappedAnchor) {
    if (!englishHeading) {
      throw new Error(
        `zh-Hans anchor map source is stale: ${routePath}#${anchor}`,
      );
    }
    if (!localizedHeadings.some(
      (heading) => heading.isAddressable && heading.id === mappedAnchor,
    )) {
      throw new Error(
        `zh-Hans anchor map target is stale: ${routePath}#${mappedAnchor}`,
      );
    }
    return `${routePath}${query}#${encodeURIComponent(mappedAnchor)}`;
  }

  const comparableLabel = comparableText(label);
  const matches = localizedHeadings.filter((heading) => {
    const comparableHeading = comparableText(heading.text);
    return heading.isAddressable &&
      comparableLabel !== "" &&
      comparableLabel === comparableHeading;
  });
  if (matches.length === 1) {
    return `${routePath}${query}#${encodeURIComponent(matches[0].id)}`;
  }

  if (englishHeading) {
    return `pathname:///docs${routePath}${query}#${encodedAnchor}`;
  }
  return url;
}

function visit(node, filePath) {
  if (!node || typeof node !== "object") {
    return;
  }
  if (node.type === "link") {
    node.url = normalizeDocLink(node.url, filePath);
    node.url = localizeDocAnchor(node.url, filePath, nodeText(node));
  }
  if (Array.isArray(node.children)) {
    for (const child of node.children) {
      visit(child, filePath);
    }
  }
}

export default function normalizeDocLinks() {
  return (tree, file) => {
    if (file?.path) {
      visit(tree, file.path);
    }
  };
}
