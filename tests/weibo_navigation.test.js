const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

class Element {
  constructor(dataset = {}) {
    this.dataset = dataset;
    this.children = [];
    this.listeners = new Map();
    this.className = "";
    this.value = "";
    this.style = { setProperty() {}, removeProperty() {} };
    this.classList = { add() {}, remove() {}, contains() { return false; }, toggle() { return false; } };
  }

  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  addEventListener(type, listener) { this.listeners.set(type, listener); }
  setAttribute() {}
  focus() {}
  scrollIntoView() {}
}

async function flush() {
  for (let turn = 0; turn < 4; turn += 1) await new Promise((resolve) => setImmediate(resolve));
}

test("leaving focused post ignores its late response", async () => {
  const profile = new Element({ accountSlug: "large" });
  const results = new Element();
  const dateInput = new Element();
  const dateMode = new Element();
  const queryInput = new Element();
  const allPosts = new Element({ mode: "posts" });
  dateMode.value = "before";
  const pending = [];
  const selectors = new Map([
    [".weibo-profile", profile], ["#weibo-results", results], ["#weibo-date", dateInput],
    ["#weibo-date-mode", dateMode], ["#weibo-query", queryInput],
  ]);
  const document = {
    body: new Element(),
    createElement() { return new Element(); },
    querySelector(selector) { return selectors.get(selector) || null; },
    querySelectorAll(selector) { return selector === "[data-mode]" ? [allPosts] : []; },
  };
  const window = {
    location: { href: "https://archive.test/weibo/large?post=1", search: "?post=1" },
    addEventListener() {}, matchMedia() { return { matches: false }; }, scrollTo() {}, scrollY: 0,
  };
  const context = {
    document, window, history: { replaceState() {} }, URL, URLSearchParams,
    requestAnimationFrame(callback) { callback(); }, setImmediate,
    fetch(url) { return new Promise((resolve) => pending.push({ url, resolve })); },
  };

  const script = fs.readFileSync(path.join(__dirname, "..", "app", "static", "weibo.js"), "utf8");
  vm.runInNewContext(script, context);
  allPosts.listeners.get("click")();
  assert.equal(pending.length, 2);

  pending[1].resolve({ ok: true, json: async () => ({ items: [{ id: 2, posted_at: "2026-10-16", text_content: "列表微博", media: [] }] }) });
  await flush();

  pending[0].resolve({ ok: true, json: async () => ({ id: 1, posted_at: "2026-10-15", text_content: "旧的聚焦微博", media: [] }) });
  await flush();
  assert.equal(results.children[0].children[0].id, "post-2");
});

test("mobile navigation hides date range selection and uses full-width floating fields", () => {
  const stylesheet = fs.readFileSync(path.join(__dirname, "..", "app", "static", "style.css"), "utf8");

  assert.match(stylesheet, /\.weibo-navigation__panel \{[^}]*display: grid; gap: 8px;/);
  assert.match(stylesheet, /\.weibo-navigation \.weibo-tabs \{ display: grid; grid-template-columns: repeat\(4, minmax\(0, 1fr\)\);/);
  assert.match(stylesheet, /\.weibo-navigation \.weibo-search \{[^}]*grid-template-columns: 84px minmax\(0, 1fr\) max-content;/);
  assert.match(stylesheet, /\.weibo-navigation \.weibo-search #weibo-date-mode \{ display: none; \}/);
  assert.match(stylesheet, /\.weibo-navigation\.is-floating\.is-open \.weibo-navigation__panel \{[^}]*bottom: 14px;[^}]*align-content: start;/);
  assert.match(stylesheet, /\.weibo-navigation\.is-floating\.is-open \.weibo-tabs \{ grid-template-columns: 1fr; \}/);
  assert.match(stylesheet, /\.weibo-navigation\.is-floating\.is-open \.weibo-tabs \[data-mode="search"\] \{ display: none; \}/);
  assert.match(stylesheet, /\.weibo-navigation\.is-floating\.is-open \.weibo-search \{[^}]*grid-template-columns: 1fr;/);
  assert.match(stylesheet, /\.weibo-navigation\.is-floating\.is-open \.weibo-search \.weibo-date-field, \.weibo-navigation\.is-floating\.is-open \.weibo-search #weibo-query \{ grid-column: 1 \/ -1; \}/);
  assert.match(stylesheet, /\.weibo-navigation\.is-floating\.is-open \.weibo-search button \{[^}]*width: 50%;/);
  assert.match(stylesheet, /\.weibo-navigation\.is-floating\.is-open \.weibo-search button \{[^}]*background: var\(--accent\);/);
  assert.match(stylesheet, /\.weibo-post-media \{ display: grid; grid-template-columns: repeat\(3, minmax\(0, 1fr\)\);/);
  assert.match(stylesheet, /\.weibo-media-grid \{ grid-template-columns: repeat\(3, minmax\(0, 1fr\)\);/);
  const script = fs.readFileSync(path.join(__dirname, "..", "app", "static", "weibo.js"), "utf8");
  assert.match(script, /\? "输入关键词查询" : "搜索微博文案"/);
});

test("weibo profile removes the archive eyebrow and supplies a visible mobile date hint", () => {
  const template = fs.readFileSync(path.join(__dirname, "..", "app", "templates", "weibo_account.html"), "utf8");
  const script = fs.readFileSync(path.join(__dirname, "..", "app", "static", "weibo.js"), "utf8");
  const stylesheet = fs.readFileSync(path.join(__dirname, "..", "app", "static", "style.css"), "utf8");

  assert.doesNotMatch(template, /WEIBO ARCHIVE/);
  assert.match(template, /class="weibo-date-field"/);
  assert.match(template, /年\/月\/日/);
  assert.doesNotMatch(stylesheet, /yyyy\/mm\/dd|:focus-within \.weibo-date-hint/);
  assert.match(script, /function updateQueryPlaceholder\(\)/);
  assert.match(script, /\? "输入关键词查询" : "搜索微博文案"/);
  assert.match(stylesheet, /\.weibo-profile__identity \{ display: grid; gap: 10px; padding-top: 10px;/);
  assert.match(stylesheet, /\.weibo-profile__identity p \{ margin: 0;/);
});

test("wide screens reveal the outer navigation rail only after the profile header leaves view", () => {
  const stylesheet = fs.readFileSync(path.join(__dirname, "..", "app", "static", "style.css"), "utf8");
  const script = fs.readFileSync(path.join(__dirname, "..", "app", "static", "weibo.js"), "utf8");

  assert.match(stylesheet, /\.weibo-navigation\.is-desktop-floating \{ position: fixed;[^}]*overflow-x: hidden;/);
  assert.match(stylesheet, /@media \(min-width: 1220px\) \{\n  \.weibo-navigation-placeholder \{ display: block; height: 0; \}/);
  assert.match(script, /function updateDesktopNavigation\(\)/);
  assert.match(stylesheet, /\.weibo-post-media \{ display: grid; grid-template-columns: repeat\(3, minmax\(0, 1fr\)\);/);
  assert.match(stylesheet, /\.weibo-media-grid \{ grid-template-columns: repeat\(4, minmax\(0, 1fr\)\);/);
});

test("media gallery appends later pages as the reader nears the bottom", () => {
  const script = fs.readFileSync(path.join(__dirname, "..", "app", "static", "weibo.js"), "utf8");

  assert.match(script, /const params = new URLSearchParams\(\{ page_size: "36" \}\);/);
  assert.match(script, /if \(state\.cursor\) params\.set\("cursor", state\.cursor\);/);
  assert.match(script, /media\.forEach\(\(item\) => state\.grid\.append\(mediaButton/);
  assert.match(script, /function maybeLoadMoreMedia\(\)/);
  assert.match(script, /pageBottom >= document\.documentElement\.scrollHeight - 1600/);
  assert.match(script, /正在加载更多图片与视频，请稍候…/);
});

test("all-post view appends older posts without dropping its active filters", () => {
  const script = fs.readFileSync(path.join(__dirname, "..", "app", "static", "weibo.js"), "utf8");

  assert.match(script, /function loadNextPostsPage\(\)/);
  assert.match(script, /const params = new URLSearchParams\(\{ page_size: "50" \}\);/);
  assert.match(script, /if \(state\.query\) params\.set\("q", state\.query\);/);
  assert.match(script, /else if \(state\.date\) params\.set\(state\.dateMode === "exact" \? "exact_date" : "before_date", state\.date\);/);
  assert.match(script, /payload\.items\.forEach\(\(post\) => state\.list\.append\(postArticle\(post\)\)\);/);
  assert.match(script, /function maybeLoadMorePosts\(\)/);
});
