// Loads the duel page's scripts against a permissive stub DOM, then evaluates the
// expression in argv[3] in the same context and prints its JSON value. Lets tests
// drive window.SuperdnaDuel, the page's real duel logic, without a browser.
"use strict";
const fs = require("fs");
const vm = require("vm");

const html = fs.readFileSync(process.argv[2], "utf8");
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1]);

function stub() {
  const fn = function () {};
  return new Proxy(fn, {
    get(t, p) {
      if (p === Symbol.toPrimitive) return () => "";
      if (!(p in t)) t[p] = stub();
      return t[p];
    },
    set(t, p, v) { t[p] = v; return true; },
    apply() { return stub(); },
  });
}

const document = { getElementById: () => stub(), createElement: () => stub(),
  querySelectorAll: () => [], addEventListener() {} };
const window = { document, addEventListener() {} };
const context = vm.createContext({
  window, document, console, location: { hash: "" }, history: { replaceState() {} },
  navigator: {}, URLSearchParams, TextEncoder, TextDecoder, atob, btoa, Uint8Array,
  Set, Map, Math, JSON, Number, String, Array, Object, Error, RegExp,
});
for (const code of scripts) vm.runInContext(code, context);
const value = vm.runInContext(process.argv[3] || "null", context);
process.stdout.write(JSON.stringify(value === undefined ? null : value));
