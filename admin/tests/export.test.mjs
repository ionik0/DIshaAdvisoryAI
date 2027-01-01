import assert from "node:assert/strict";
import { resolveObjectURL } from "node:buffer";
import test from "node:test";
import { exportSummary } from "../src/features/evaluations/export.ts";

test("Download JSON exports the dashboard and releases its temporary URL", async (t) => {
  const data = { checked: "2026-12-31T01:00:00Z", snapshot: null, days: [] };
  const link = { click: t.mock.fn(), remove: t.mock.fn() };
  const prior = globalThis.document;
  t.after(() => { globalThis.document = prior; });
  globalThis.document = {
    createElement(name) { assert.equal(name, "a"); return link; },
    body: { appendChild(element) { assert.equal(element, link); } },
  };
  exportSummary(data);
  assert.equal(link.download, "disha-evaluations-2026-12-31.json");
  assert.equal(link.click.mock.callCount(), 1);
  assert.equal(link.remove.mock.callCount(), 1);
  const blob = resolveObjectURL(link.href);
  assert.equal(blob.type, "application/json");
  assert.deepEqual(JSON.parse(await blob.text()), data);
  await new Promise((resolve) => setTimeout(resolve, 1100));
  assert.equal(resolveObjectURL(link.href), undefined);
});
