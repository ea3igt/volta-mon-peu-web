const ROUTES_URL =
  "https://raw.githubusercontent.com/Ercoman2/GPX-LVM/main/routes.csv";
const FINGERPRINT_URL =
  "https://ea3igt.github.io/volta-mon-peu-web/data/source-fingerprint.txt";
const YOUTUBE_FEED_URL =
  "https://www.youtube.com/feeds/videos.xml?channel_id=UCDawX1bxeC4-hZiGnkqevbw";
const YOUTUBE_IDS_URL =
  "https://ea3igt.github.io/volta-mon-peu-web/data/youtube-video-ids.txt";
const DISPATCH_URL =
  "https://api.github.com/repos/ea3igt/volta-mon-peu-web/actions/workflows/actualitza-i-publica.yml/dispatches";

async function fetchWithoutCache(url) {
  const separator = url.includes("?") ? "&" : "?";
  return fetch(`${url}${separator}check=${Date.now()}`, {
    cache: "no-store",
    signal: AbortSignal.timeout(10000),
    headers: {
      "Cache-Control": "no-cache",
    },
  });
}

// Limit CPU and memory independently of the size of the journey's statistics.
// If the source grows beyond this budget, dispatch GitHub instead of parsing it.
async function readBounded(response, limit) {
  const reader = response.body.getReader();
  const chunks = [];
  let size = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > limit) throw new Error(`Resposta superior al límit de ${limit} bytes.`);
      chunks.push(value);
    }
  } finally {
    await reader.cancel();
  }
  const data = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) {
    data.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return data;
}

async function sha256Prefix(data) {
  const digest = await crypto.subtle.digest("SHA-256", data);
  return [...new Uint8Array(digest)]
    .map((byte) => byte.toString(16).padStart(2, "0"))
    .join("")
    .slice(0, 16);
}

async function compareSourceFingerprint() {
  const [routesResponse, fingerprintResponse] = await Promise.all([
    fetchWithoutCache(ROUTES_URL),
    fetchWithoutCache(FINGERPRINT_URL),
  ]);

  if (!routesResponse.ok) {
    throw new Error(`No es pot llegir routes.csv: HTTP ${routesResponse.status}`);
  }
  if (!fingerprintResponse.ok) {
    throw new Error(`No es pot llegir source-fingerprint.txt: HTTP ${fingerprintResponse.status}`);
  }

  const [routesData, fingerprintData] = await Promise.all([
    readBounded(routesResponse, 128 * 1024),
    readBounded(fingerprintResponse, 128),
  ]);
  const previousFingerprint = new TextDecoder().decode(fingerprintData).trim();

  if (!/^[0-9a-f]{16}$/i.test(previousFingerprint || "")) {
    throw new Error("source-fingerprint.txt no conté un fingerprint vàlid.");
  }

  const currentFingerprint = await sha256Prefix(routesData);
  return {
    changed: currentFingerprint !== previousFingerprint,
    currentFingerprint,
    previousFingerprint,
  };
}

async function compareYouTube() {
  const [feed, published] = await Promise.all([
    fetchWithoutCache(YOUTUBE_FEED_URL),
    fetchWithoutCache(YOUTUBE_IDS_URL),
  ]);
  if (!feed.ok || !published.ok) throw new Error(`YouTube HTTP ${feed.status}; catàleg HTTP ${published.status}`);
  const [feedBytes, publishedBytes] = await Promise.all([
    readBounded(feed, 128 * 1024), readBounded(published, 64 * 1024),
  ]);
  const xml = new TextDecoder().decode(feedBytes);
  if (!xml.includes("<yt:channelId>UCDawX1bxeC4-hZiGnkqevbw</yt:channelId>")) throw new Error("Canal de YouTube no verificat.");
  const ids = [...xml.matchAll(/<yt:videoId>([A-Za-z0-9_-]{11})<\/yt:videoId>/g)].map(match => match[1]);
  if (!ids.length) throw new Error("Canal de YouTube sense vídeos verificables.");
  const known = new Set(new TextDecoder().decode(publishedBytes).trim().split(/\s+/));
  if (![...known].every(id => /^[A-Za-z0-9_-]{11}$/.test(id))) throw new Error("Catàleg publicat invàlid.");
  return ids.some(id => !known.has(id));
}

async function dispatchWorkflow(env, origin = "cloudflare") {
  if (!env.GITHUB_TOKEN) {
    throw new Error("Falta configurar el secret GITHUB_TOKEN.");
  }

  const response = await fetch(DISPATCH_URL, {
    method: "POST",
    headers: {
      Accept: "application/vnd.github+json",
      Authorization: `Bearer ${env.GITHUB_TOKEN}`,
      "Content-Type": "application/json",
      "X-GitHub-Api-Version": "2026-03-10",
      "User-Agent": "volta-mon-peu-scheduler",
    },
    body: JSON.stringify({
      ref: "main",
      inputs: {
        origen: origin,
      },
    }),
  });

  const result = await response.text();
  if (!response.ok) {
    throw new Error(`GitHub no ha acceptat l'execució: ${response.status} ${result}`);
  }

  console.info({
    message: "Workflow de GitHub iniciat correctament.",
    status: response.status,
  });
}

async function runScheduled(env, cron, scheduledTime) {
  console.info({ message: "Comprovació programada iniciada.", cron });

  let comparison;
  try {
    comparison = await compareSourceFingerprint();
  } catch (error) {
    console.warn({
      message: "No s'ha pogut comparar el fingerprint; s'inicia GitHub per seguretat.",
      error: error instanceof Error ? error.message : String(error),
    });
  }

  if (comparison && !comparison.changed) {
    let youtubeChanged = false;
    try {
      youtubeChanged = await compareYouTube();
    } catch (error) {
      // If the public feed is blocked, retry the catalogue every 30 minutes,
      // not every 10 minutes; the GPX trigger remains fully independent.
      const minute = new Date(scheduledTime).getUTCMinutes();
      youtubeChanged = minute === 15 || minute === 45;
      console.warn({ message: "Feed de YouTube no disponible; comprovació de reforç.", error: String(error), youtubeChanged });
    }
    if (youtubeChanged) {
      console.info({ message: "Comprovació independent de YouTube necessària." });
      await dispatchWorkflow(env, "cloudflare-youtube");
      return;
    }
    console.info({
      message: "No hi ha dades noves; no s'inicia GitHub.",
      fingerprint: comparison.currentFingerprint,
    });
    return;
  }

  if (comparison) {
    console.info({
      message: "S'han detectat dades noves.",
      anterior: comparison.previousFingerprint,
      actual: comparison.currentFingerprint,
    });
  }

  await dispatchWorkflow(env);
}

export default {
  async fetch() {
    return new Response(
      "Planificador actiu. Les actualitzacions només s'inicien mitjançant el Cron Trigger.",
      {
        headers: {
          "Content-Type": "text/plain; charset=UTF-8",
        },
      },
    );
  },

  async scheduled(controller, env, ctx) {
    ctx.waitUntil(runScheduled(env, controller.cron, controller.scheduledTime));
  },
};
