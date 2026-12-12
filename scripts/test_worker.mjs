import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { webcrypto } from "node:crypto";
import vm from "node:vm";

const source = await readFile(new URL("../cloudflare/worker.js", import.meta.url), "utf8");
const routes = "stage,date\n1,2026-10-24\n";
const digest = Buffer.from(await webcrypto.subtle.digest("SHA-256", Buffer.from(routes))).toString("hex").slice(0, 16);

const videoId = "abcdefghijk";
const channelId = "UCDawX1bxeC4-hZiGnkqevbw";
const feed = `<feed><yt:channelId>${channelId.slice(2)}</yt:channelId><entry><yt:videoId>${videoId}</yt:videoId><yt:channelId>${channelId}</yt:channelId></entry></feed>`;
async function run({ fingerprint = digest, manifest = routes, status = 200, youtube = feed, known = videoId, feedStatus = 200, minute = 5 } = {}) {
  const requests = [];
  const logs = [];
  const context = vm.createContext({
    crypto: webcrypto, Uint8Array, TextDecoder, AbortSignal, Date,
    console: { info: entry => logs.push(entry), warn: entry => logs.push(entry) },
    fetch: async (url, options) => {
      requests.push({ url, options });
      if (options?.method === "POST") return new Response(null, { status: 204 });
      if (url.includes("routes.csv")) return new Response(manifest);
      if (url.includes("feeds/videos.xml")) return new Response(youtube, {status: feedStatus});
      if (url.includes("youtube-video-ids.txt")) return new Response(known + "\n");
      assert.ok(url.includes("source-fingerprint.txt"), "Must never fetch stats.json");
      return new Response(fingerprint + "\n", { status });
    },
  });
  vm.runInContext(source.replace("export default", "globalThis.worker ="), context);
  let pending;
  await context.worker.scheduled({ cron: "test", scheduledTime: Date.UTC(2026, 11, 12, 12, minute) }, { GITHUB_TOKEN: "test-only" }, { waitUntil: promise => pending = promise });
  await pending;
  const dispatch = requests.find(request => request.options?.method === "POST");
  return { requests, logs, dispatched: !!dispatch, origin: dispatch && JSON.parse(dispatch.options.body).inputs.origen };
}

assert.equal((await run()).dispatched, false, "Matching fingerprints must not dispatch");
assert.equal((await run({ fingerprint: "0".repeat(16) })).dispatched, true, "New data must dispatch");
assert.equal((await run({ fingerprint: "invalid" })).dispatched, true, "Invalid fingerprint must dispatch safely");
assert.equal((await run({ status: 404 })).dispatched, true, "Missing file must dispatch safely");
assert.equal((await run({ manifest: "x".repeat(200000) })).dispatched, true, "Oversized manifest must dispatch safely");
assert.equal((await run({ fingerprint: "x".repeat(2000000) })).dispatched, true, "Oversized fingerprint must dispatch safely");
assert.equal((await run({ known: "ABCDEFGHIJK" })).origin, "cloudflare-youtube", "New video without GPX must dispatch only YouTube");
assert.equal((await run({ known: "ABCDEFGHIJK", fingerprint: "0".repeat(16) })).origin, "cloudflare", "GPX change takes precedence");
assert.equal((await run({ feedStatus: 403 })).dispatched, false, "Feed failure does not dispatch at each poll");
assert.equal((await run({ feedStatus: 403, minute: 15 })).origin, "cloudflare-youtube", "Feed failure has a half-hourly fallback");
assert.equal((await run({ youtube: "<html>error</html>", minute: 45 })).origin, "cloudflare-youtube");
assert.equal((await run({ youtube: feed.replace(channelId.slice(2), "unrelated"), known: "ABCDEFGHIJK" })).dispatched, false, "A matching entry cannot validate a mismatched feed header");
const foreignEntry = "<entry><yt:videoId>ABCDEFGHIJK</yt:videoId><yt:channelId>unrelated</yt:channelId></entry>";
assert.equal((await run({ youtube: feed.replace("</feed>", foreignEntry + "</feed>") })).dispatched, false, "Foreign entries must not dispatch");
console.log("13 comprovacions correctes: GPX, YouTube, preferència i reforç davant errors.");
