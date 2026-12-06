// Runs the inline scripts of a generated page against a minimal fake DOM and prints
// what every element ended up holding, as JSON. Used by tests that need to check the
// rendered output of a page rather than the text of its template. Node only, no deps.
"use strict";
const fs = require("fs");
const vm = require("vm");

const html = fs.readFileSync(process.argv[2], "utf8");
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1]);

// getElementById behaves like a browser: it returns null for an id that is neither
// in the page's own markup nor written later into some element's innerHTML. Without
// this, a render target deleted from the template would be silently invented here and
// every test against it would pass.
const idsIn = (markup) => new Set([...markup.matchAll(/\bid="([^"]+)"/g)].map((m) => m[1]));
const known = idsIn(html.replace(/<script>[\s\S]*?<\/script>/g, ""));
const elements = {};
function element(id) {
  if (!elements[id]) {
    const attrs = {};
    let inner = "";
    elements[id] = {
      id, textContent: "", hidden: /\bhidden\b/.test(
        (html.match(new RegExp(`<[^>]*id="${id}"[^>]*>`)) || [""])[0]),
      get innerHTML() { return inner; },
      set innerHTML(v) { inner = String(v); idsIn(inner).forEach((i) => known.add(i)); },
      style: {}, dataset: {},
      classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } },
      setAttribute(k, v) { attrs[k] = String(v); },
      getAttribute(k) { return k in attrs ? attrs[k] : null; },
      addEventListener() {}, removeEventListener() {},
      querySelectorAll() { return []; }, querySelector() { return null; },
      appendChild(c) { return c; }, focus() {}, scrollIntoView() {},
    };
  }
  return elements[id];
}
const lookup = (id) => (known.has(id) ? element(id) : null);

const document = {
  title: "",
  getElementById: lookup,
  querySelectorAll() { return []; },
  querySelector() { return null; },
  createElement() { return element("__created_" + Object.keys(elements).length); },
  addEventListener() {},
  documentElement: element("__html"),
  body: element("__body"),
};
const window = { document, addEventListener() {}, matchMedia() { return { matches: false, addEventListener() {} }; } };
const context = vm.createContext({ window, document, console, Number, Math, JSON, String,
  Array, Object, Date, Intl, RegExp, Error, Set, Map, Uint8Array, TextEncoder, TextDecoder,
  atob, btoa, URLSearchParams, navigator: {}, location: { hash: "", search: "" },
  history: { replaceState() {} }, setTimeout() {}, requestAnimationFrame() {} });

for (const code of scripts) vm.runInContext(code, context, { filename: process.argv[2] });

const out = {};
for (const [id, el] of Object.entries(elements)) {
  out[id] = { innerHTML: el.innerHTML, textContent: el.textContent, hidden: el.hidden };
}
out.__title = document.title;
process.stdout.write(JSON.stringify(out));
