import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import {
  localizeDocAnchor,
  normalizeDocLink,
} from "../src/remark/normalize-doc-links.mjs";

const englishDoc = "/repo/website/docs/user-guide/desktop.md";
const localizedDoc = "/repo/website/i18n/zh-Hans/docusaurus-plugin-content-docs/current/user-guide/desktop.md";

test("normalizes English relative Markdown file links to route paths", () => {
  assert.equal(
    normalizeDocLink("./features/voice-mode.md#setup", englishDoc),
    "/user-guide/features/voice-mode#setup",
  );
  assert.equal(
    normalizeDocLink("../reference/faq.mdx", englishDoc),
    "/reference/faq",
  );
});

test("normalizes localized and fallback file links to the same route", () => {
  for (const file of [englishDoc, localizedDoc]) {
    assert.equal(
      normalizeDocLink("./features/voice-mode.md", file),
      "/user-guide/features/voice-mode",
    );
  }
});

test("removes the duplicated site base from generated doc routes", () => {
  assert.equal(
    normalizeDocLink("/docs/user-guide/skills/bundled/example#usage", englishDoc),
    "/user-guide/skills/bundled/example#usage",
  );
});

test("preserves links that are not Markdown file or duplicated-base links", () => {
  const urls = [
    "#local-section",
    "https://example.com/doc.md",
    "mailto:docs@example.com",
    "pathname:///docs/reference/faq",
    "/reference/faq",
  ];
  for (const url of urls) {
    assert.equal(normalizeDocLink(url, englishDoc), url);
  }
});

function localizedFixture({ englishHeading, localizedHeading }) {
  const site = fs.mkdtempSync(path.join(os.tmpdir(), "hermes-doc-links-"));
  const englishRoot = path.join(site, "docs");
  const localizedRoot = path.join(
    site,
    "i18n",
    "zh-Hans",
    "docusaurus-plugin-content-docs",
    "current",
  );
  const source = path.join(localizedRoot, "guide", "source.md");
  const englishSource = path.join(englishRoot, "guide", "source.md");
  const englishTarget = path.join(englishRoot, "guide", "target.md");
  const localizedTarget = path.join(localizedRoot, "guide", "target.md");
  for (const file of [source, englishSource, englishTarget, localizedTarget]) {
    fs.mkdirSync(path.dirname(file), { recursive: true });
  }
  fs.writeFileSync(source, "# Source\n");
  fs.writeFileSync(englishSource, "# Source\n");
  fs.writeFileSync(englishTarget, `# Target\n\n## ${englishHeading}\n`);
  fs.writeFileSync(localizedTarget, `# 目标\n\n## ${localizedHeading}\n`);
  return { site, source, englishSource };
}

test("rewrites a localized anchor to the unique translated heading ID", () => {
  const fixture = localizedFixture({
    englishHeading: "Current Section",
    localizedHeading: "当前章节",
  });
  try {
    assert.equal(
      localizeDocAnchor(
        "/guide/target#current-section",
        fixture.source,
        "当前章节",
      ),
      "/guide/target#%E5%BD%93%E5%89%8D%E7%AB%A0%E8%8A%82",
    );
  } finally {
    fs.rmSync(fixture.site, { recursive: true, force: true });
  }
});

test("never replaces a specific section anchor with an implicit H1 slug", () => {
  const fixture = localizedFixture({
    englishHeading: "Current Section",
    localizedHeading: "当前章节",
  });
  try {
    assert.equal(
      localizeDocAnchor(
        "/guide/target#current-section",
        fixture.source,
        "目标",
      ),
      "pathname:///docs/guide/target#current-section",
    );
  } finally {
    fs.rmSync(fixture.site, { recursive: true, force: true });
  }
});

test("the checked zh-Hans anchor map resolves real source and target headings", () => {
  const mapPath = path.resolve(
    import.meta.dirname,
    "../src/remark/zh-Hans-anchor-map.json",
  );
  const anchorMap = JSON.parse(fs.readFileSync(mapPath, "utf8"));
  const entries = Object.entries(anchorMap);
  const source = path.resolve(
    import.meta.dirname,
    "../i18n/zh-Hans/docusaurus-plugin-content-docs/current/user-guide/cli.md",
  );

  assert.equal(entries.length, 11);
  for (const [englishTarget, localizedAnchor] of entries) {
    assert.equal(
      decodeURIComponent(localizeDocAnchor(englishTarget, source, "Page title")),
      `${englishTarget.slice(0, englishTarget.indexOf("#"))}#${localizedAnchor}`,
    );
  }
});

test("uses an explicit English route only after verifying its anchor", () => {
  const fixture = localizedFixture({
    englishHeading: "Current Section",
    localizedHeading: "旧章节",
  });
  try {
    assert.equal(
      localizeDocAnchor(
        "/guide/target#current-section",
        fixture.source,
        "Missing Section",
      ),
      "pathname:///docs/guide/target#current-section",
    );
    assert.equal(
      localizeDocAnchor(
        "/guide/target#not-a-real-section",
        fixture.source,
        "Missing Section",
      ),
      "/guide/target#not-a-real-section",
    );
  } finally {
    fs.rmSync(fixture.site, { recursive: true, force: true });
  }
});

test("preserves an existing localized explicit heading ID", () => {
  const fixture = localizedFixture({
    englishHeading: "Current Section",
    localizedHeading: "当前章节 {#current-section}",
  });
  try {
    assert.equal(
      localizeDocAnchor(
        "/guide/target#current-section",
        fixture.source,
        "当前章节",
      ),
      "/guide/target#current-section",
    );
  } finally {
    fs.rmSync(fixture.site, { recursive: true, force: true });
  }
});

test("uses the active Docusaurus locale with an English vfile path", () => {
  const fixture = localizedFixture({
    englishHeading: "Current Section",
    localizedHeading: "当前章节",
  });
  const previousLocale = process.env.DOCUSAURUS_CURRENT_LOCALE;
  process.env.DOCUSAURUS_CURRENT_LOCALE = "zh-Hans";
  try {
    assert.equal(
      localizeDocAnchor(
        "target#current-section",
        fixture.englishSource,
        "当前章节",
      ),
      "/guide/target#%E5%BD%93%E5%89%8D%E7%AB%A0%E8%8A%82",
    );
  } finally {
    if (previousLocale === undefined) {
      delete process.env.DOCUSAURUS_CURRENT_LOCALE;
    } else {
      process.env.DOCUSAURUS_CURRENT_LOCALE = previousLocale;
    }
    fs.rmSync(fixture.site, { recursive: true, force: true });
  }
});
