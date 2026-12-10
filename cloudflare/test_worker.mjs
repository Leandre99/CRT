// node test_worker.mjs : vérifie l'appel à GitHub sans réseau
import assert from "node:assert";
import { reveiller } from "./worker.js";
let appel;
await reveiller({ GITHUB_TOKEN: "x" }, async (url, opt) => { appel = { url, opt }; return { status: 204 }; });
assert.match(appel.url, /Leandre99\/CRT\/actions\/workflows\/signaux\.yml\/dispatches$/);
assert.equal(JSON.parse(appel.opt.body).ref, "main");
assert.equal(appel.opt.headers.Authorization, "Bearer x");
await assert.rejects(reveiller({ GITHUB_TOKEN: "x" }, async () => ({ status: 403, text: async () => "non" })), /403/);
await assert.rejects(reveiller({}), /GITHUB_TOKEN/);
console.log("worker : OK");
