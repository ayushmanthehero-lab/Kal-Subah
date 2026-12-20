#!/usr/bin/env node
/** Optional integration QA: DOM emulation, no visual checks.
 * Run through smoke_dom.py so the API and this child share an isolated test run.
 * No CSS, browser rendering, Cognito, AWS deployment or external source fetch is
 * tested. Only dialog open/close and scrollTo behavior are replaced by shims.
 */
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {createRequire} from "node:module";
import {fileURLToPath, pathToFileURL} from "node:url";
import path from "node:path";

const require = createRequire(import.meta.url);
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const args = process.argv.slice(2);
const option = name => args[args.indexOf(name) + 1];
const report = {
  method: "DOM emulation, no visual checks", status: "failed", checks: [],
  coverage: "Synthetic QA timestamps only; acknowledgement and decisions use the real API.",
  limits: ["No CSS or visual layout checks", "No browser accessibility or modal focus checks",
    "No Cognito, AWS, real public-source fetches, or live school data tested"],
  polyfills: ["HTMLDialogElement.showModal/close", "window.scrollTo"],
};
let dom;
const runtimeErrors = [];
const requests = [];
const nativeFetch = globalThis.fetch;
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
process.on("unhandledRejection", error => runtimeErrors.push(String(error?.stack || error)));

function record(name, details) { report.checks.push({name, status: "passed", details}); }
function one(selector, scope = document) {
  const node = scope.querySelector(selector);
  assert.ok(node, `Missing DOM element: ${selector}`);
  return node;
}
function byText(selector, label, scope = document) {
  const node = [...scope.querySelectorAll(selector)].find(n => n.textContent.trim() === label);
  assert.ok(node, `Missing ${selector} with text: ${label}`);
  return node;
}
function field(label, scope = document) {
  const title = byText("label", label, scope);
  assert.ok(title.control, `Label is not associated with a form control: ${label}`);
  return title.control;
}
function fill(input, value) {
  input.value = String(value);
  input.dispatchEvent(new Event("input", {bubbles: true}));
  input.dispatchEvent(new Event("change", {bubbles: true}));
}
function clickText(label, scope = document) {
  const node = byText("button", label, scope);
  assert.equal(node.disabled, false, `Button is unexpectedly disabled: ${label}`);
  node.click();
}
async function until(predicate, explanation, timeout = 12000) {
  const end = Date.now() + timeout;
  while (Date.now() < end) {
    if (runtimeErrors.length) throw new Error(runtimeErrors.join("\n"));
    if (predicate()) return;
    await sleep(20);
  }
  const alerts = [...document.querySelectorAll('[role="alert"], .guided-alert, #boot-message')]
    .filter(n => !n.hidden).map(n => n.textContent.trim()).filter(Boolean);
  throw new Error(`Timed out: ${explanation}. Visible messages: ${alerts.join(" | ")}`);
}

async function run() {
  assert.ok(args.includes("--base") && args.includes("--fixture"), "Run through scripts/smoke_dom.py");
  const base = new URL(option("--base"));
  assert.equal(base.hostname, "127.0.0.1", "The DOM runner accepts only the coordinator's loopback API");
  assert.equal(base.protocol, "http:");
  const fixture = JSON.parse(await readFile(option("--fixture"), "utf8"));
  assert.equal(fixture.school_id, "qa-dom-school");
  assert.equal(fixture.source_id, "qa-dom-source");
  assert.equal(fixture.coverage_simulated, true);
  let JSDOM, VirtualConsole;
  try { ({JSDOM, VirtualConsole} = require("jsdom")); }
  catch { throw new Error("Install optional jsdom@31.3.0 outside the project and supply --node-modules to smoke_dom.py"); }
  report.runtime = {node: process.version, jsdom: require("jsdom/package.json").version};
  const virtualConsole = new VirtualConsole();
  virtualConsole.on("jsdomError", error => runtimeErrors.push(error.stack || String(error)));
  dom = new JSDOM(await readFile(path.join(root, "frontend/index.html"), "utf8"), {
    url: base.href, runScripts: "outside-only", pretendToBeVisual: true, virtualConsole,
  });
  const {window} = dom;
  // Bind the actual DOM realm. Timers, fetch and AbortController remain Node's.
  for (const name of ["window", "document", "location", "history", "localStorage", "sessionStorage",
    "navigator", "Node", "Element", "HTMLElement", "Event", "CustomEvent", "EventTarget"])
    Object.defineProperty(globalThis, name, {value: name === "window" ? window : window[name], configurable: true, writable: true});
  globalThis.requestAnimationFrame = window.requestAnimationFrame.bind(window);
  globalThis.cancelAnimationFrame = window.cancelAnimationFrame.bind(window);
  window.HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  window.HTMLDialogElement.prototype.close = function (value = "") {
    this.returnValue = value; this.open = false; this.dispatchEvent(new Event("close"));
  };
  window.scrollTo = () => {};
  window.addEventListener("error", event => runtimeErrors.push(String(event.error?.stack || event.message)));
  window.eval(await readFile(path.join(root, "frontend/config.js"), "utf8"));
  // An existing deployment config must never make this optional QA contact it.
  window.KAL_SUBAH_CONFIG = {API_BASE: base.origin, AUTH_MODE: "local"};
  globalThis.fetch = async (input, init = {}) => {
    const target = new URL(typeof input === "string" ? input : input.url, base);
    assert.equal(target.origin, base.origin, "Unexpected outbound request from the DOM smoke test");
    const response = await nativeFetch(target, init);
    requests.push({method: init.method || "GET", path: target.pathname, status: response.status});
    return response;
  };
  window.fetch = globalThis.fetch;
  const {app} = await import(pathToFileURL(path.join(root, "frontend/app.js")).href);
  await until(() => one("#boot-message").hidden && app.views.today, "real frontend bootstrap");
  assert.deepEqual(app.state.loadErrors, []);
  assert.equal(app.auth.user.local, true);
  assert.equal(one('#view-today [aria-label="Date to check"]').value, fixture.tomorrow);
  assert.equal(byText("button", "Tomorrow", one("#view-today")).getAttribute("aria-pressed"), "true");
  record("Real frontend imports and Tomorrow default", "The actual index, config, modules and API bootstrap load; planning date is tomorrow in IST.");

  const originalSources = (await app.api.get("/api/admin/sources", {private: true})).sources
    .filter(s => s.id !== fixture.source_id);
  async function addProfile(alias, grade, scope) {
    fill(field("Nickname or alias", scope), alias);
    fill(field("School", scope), fixture.school_id);
    fill(field("Class", scope), grade);
    clickText("Add to my morning", scope);
    await until(() => app.state.profiles.some(p => p.alias === alias)
      && one("#children-cards").getAttribute("aria-busy") === "false", "parent profile and API comparison");
  }
  await addProfile("QA younger", 4, one("#view-today"));
  clickText("Add a child", one("#view-today"));
  assert.equal(one("#app-dialog").open, true);
  await addProfile("QA older", 9, one("#app-dialog"));
  assert.equal(one("#app-dialog").open, false);
  assert.equal(one("#children-cards").querySelectorAll(".decision-card").length, 2);
  assert.ok([...one("#children-cards").querySelectorAll(".result-title")]
    .every(n => n.textContent === "We cannot confirm this activity yet"));
  record("Two-child onboarding through labelled DOM controls", "Class 4 and Class 9 profiles are saved locally and initially have no confirmed answer.");

  const upload = await app.api.post("/api/staff/uploads", {
    source_id: fixture.source_id, filename: "SYNTHETIC-QA-NOTICE.txt", content_type: "text/plain",
    content_base64: Buffer.from(fixture.original_text, "utf8").toString("base64"), confirm_authorized: true,
  }, {private: true});
  assert.equal(upload.document.status, "pending");
  assert.equal(upload.document.origin_kind, "staff_upload");
  const documentId = upload.document.id;
  one('[data-route="reviewer"]').click();
  await until(() => app.state.route === "reviewer" && document.querySelector(".guided-editor"), "guided operator review route");
  const editor = one("#view-reviewer .guided-editor");
  assert.ok(one("#view-reviewer .original-text").textContent.includes(fixture.scope_quote));
  record("Synthetic upload reaches the actual guided reviewer", "The API preserves a pending uploaded original; its exact source text is shown by the real reviewer module.");

  fill(field("Notice title", editor), "Synthetic QA winter notice");
  fill(field("Reference / circular number", editor), "QA-DOM-001");
  fill(field("Issue date", editor), fixture.today);
  fill(field("Effective from", editor), fixture.tomorrow);
  fill(field("Effective through", editor), fixture.tomorrow);
  fill(field("Passage identifying this notice and its scope", editor), fixture.scope_quote);
  function setRule(row, type, value, quote) {
    fill(field("What does it change?", row), type);
    fill(field(type === "start_time" ? "Time · IST" : "Instruction", row), value);
    const classLabel = byText("label", "Class 4", row);
    one('input[type="checkbox"]', classLabel).click();
    fill(field("Exact supporting passage", row), quote);
  }
  setRule(one(".guided-rule", editor), "attendance", "physical", fixture.attendance_quote);
  clickText("Add an instruction", editor);
  setRule([...editor.querySelectorAll(".guided-rule")][1], "start_time", "09:30", fixture.time_quote);
  assert.equal(one(".guided-form", editor).checkValidity(), true);
  clickText("Preview this interpretation", editor);
  await until(() => editor.querySelector(".guided-summary"), "server validates guided draft");
  assert.ok(one(".guided-summary", editor).textContent.includes("Class 4"));
  let noticeState = await app.api.get("/api/notices");
  assert.equal(noticeState.notices.filter(n => n.source_id === fixture.source_id).length, 0);
  assert.equal(byText("button", "Publish reviewed notice", editor).disabled, true);
  record("Preview validates evidence without publication", "Exact quotations and grade scope are checked by the API; no notice exists before publication and the confirmation checkbox is required.");

  fill(field("Notice title", editor), "Synthetic QA winter notice — reviewed");
  assert.equal(editor.querySelector(".guided-summary"), null);
  assert.equal(one(".guided-publish", editor).hidden, true);
  assert.equal(byText("button", "Publish reviewed notice", editor).disabled, true);
  assert.match(one(".guided-preview-host", editor).textContent, /draft changed/i);
  clickText("Preview this interpretation", editor);
  await until(() => editor.querySelector(".guided-summary"), "fresh preview after draft change");
  record("Editing invalidates a previously checked preview", "An input event removes the old preview and disables publication until the current draft is previewed again.");

  fill(field("Publication review note", editor), "Synthetic QA only: verified the prepared original, dates, Class 4 scope and exact quotations.");
  one('.guided-publish input[type="checkbox"]', editor).click();
  clickText("Publish reviewed notice", editor);
  await until(() => !editor.isConnected && one("#view-reviewer").textContent.includes("The reviewed notice was published"), "actual guided publication and reviewer reload");
  noticeState = await app.api.get("/api/notices");
  const published = noticeState.notices.filter(n => n.source_id === fixture.source_id);
  assert.equal(published.length, 1);
  assert.equal(published[0].document_id, documentId);
  assert.equal(published[0].review_status, "approved");
  assert.deepEqual(published[0].rules.map(r => r.grades), [[4], [4]]);
  record("Guided publication persists one scoped notice", "The real API stores approved Class 4 attendance and 09:30 instructions and the reviewer reloads successfully.");

  const requestsForChildren = [4, 9].map(grade => ({school_id: fixture.school_id, grade,
    date: fixture.tomorrow, activity: "regular", mode: "live"}));
  let comparison = await app.api.post("/api/compare", {requests: requestsForChildren});
  assert.equal(comparison.decisions[0].status, "unknown");
  assert.equal(comparison.decisions[0].attendance, "unknown");
  assert.equal(comparison.decisions[0].start_time, null);
  assert.equal(comparison.decisions[0].coverage.status, "incomplete");
  record("Publication cannot bypass source coverage review", "A published instruction still returns unknown, with no attendance or start-time claim, before QA source acknowledgement.");

  const source = (await app.api.get("/api/admin/sources", {private: true})).sources.find(s => s.id === fixture.source_id);
  assert.equal(source.coverage_review_required, true);
  await app.api.post(`/api/admin/sources/${fixture.source_id}/acknowledge`, {
    expected_version: source.version,
    review_note: "SIMULATED QA coverage only. The temporary test fixture supplies timestamps; no real source was fetched or verified.",
  }, {private: true});
  comparison = await app.api.post("/api/compare", {requests: requestsForChildren});
  assert.equal(comparison.decisions[0].status, "confirmed");
  assert.equal(comparison.decisions[0].attendance, "physical");
  assert.equal(comparison.decisions[0].start_time, "09:30");
  assert.equal(comparison.decisions[1].status, "unknown");
  assert.equal(comparison.decisions[1].attendance, "unknown");
  assert.equal(comparison.decisions[1].start_time, null);
  one('[data-route="today"]').click();
  await until(() => app.state.route === "today" && !one("#view-today").hidden, "parent route");
  await until(() => one("#children-cards").getAttribute("aria-busy") === "false", "parent route refresh");
  clickText("Check notices", one("#view-today"));
  await until(() => one("#children-cards").getAttribute("aria-busy") === "false"
    && [...one("#children-cards").querySelectorAll(".result-title")].some(n => n.textContent === "Physical classes confirmed"), "parent sees published scoped result");
  const cards = [...one("#children-cards").querySelectorAll(".decision-card")];
  const younger = cards.find(n => n.textContent.includes("QA younger"));
  const older = cards.find(n => n.textContent.includes("QA older"));
  assert.equal(one(".result-title", younger).textContent, "Physical classes confirmed");
  assert.match(younger.textContent, /9:30|09:30/);
  assert.equal(one(".result-title", older).textContent, "We cannot confirm this activity yet");
  assert.ok(!older.querySelector(".decision-facts").textContent.includes("9:30"));
  record("Parents see different answers for different classes", "After explicit synthetic coverage acknowledgement, Class 4 shows physical attendance at 09:30; Class 9 remains unknown in both API and DOM.");

  const finalSources = (await app.api.get("/api/admin/sources", {private: true})).sources.filter(s => s.id !== fixture.source_id);
  assert.deepEqual(finalSources, originalSources);
  assert.ok(requests.every(r => r.status >= 200 && r.status < 300));
  assert.ok(!requests.some(r => /\/check$|\/monitor$|\/extract$/.test(r.path)));
  assert.deepEqual(runtimeErrors, []);
  record("Real-source records untouched and runtime free of errors", "All HTTP calls stayed on the isolated loopback API; no source polling, AI extraction, external fetch or AWS action occurred.");
  report.http_requests = requests.length;
  report.http_failures = requests.filter(r => r.status >= 400);
  report.runtime_errors = runtimeErrors;
  report.synthetic_school_id = fixture.school_id;
  report.simulated_coverage = true;
  report.real_external_sources_fetched = 0;
  report.status = "passed";
}

try { await run(); }
catch (error) {
  report.error = String(error?.stack || error);
  report.http_requests = requests.length;
  report.http_failures = requests.filter(r => r.status >= 400);
  report.runtime_errors = runtimeErrors;
} finally {
  if (dom) dom.window.close();
  // The real app owns a periodic poll timer. End the isolated test only after
  // assertions finish; do not modify production timer or polling semantics.
  process.stdout.write(JSON.stringify(report, null, 2) + "\n", () => process.exit(report.status === "passed" ? 0 : 1));
}
