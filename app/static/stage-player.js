(function attachStagePlayer(global) {
  const VIDEO_PATH = /^\/video\/(BV[0-9A-Za-z]{10})\/?$/;
  const PLAYER_URL = "https://player.bilibili.com/player.html";

  function parseVideoUrl(value) {
    if (typeof value !== "string") return null;

    let parsed;
    try {
      parsed = new URL(value);
    } catch {
      return null;
    }

    const hostname = parsed.hostname.toLowerCase();
    const isBilibiliHost = hostname === "bilibili.com" || hostname.endsWith(".bilibili.com");
    const match = parsed.pathname.match(VIDEO_PATH);
    const parts = parsed.searchParams.getAll("p");
    if (!isBilibiliHost || parsed.protocol !== "https:" || !match || parts.length > 1) return null;

    const partText = parts[0] ?? "1";
    if (!/^\d+$/.test(partText)) return null;
    const part = Number(partText);
    if (!Number.isSafeInteger(part) || part < 1) return null;

    return {
      bvid: match[1],
      part,
      watchUrl: `https://www.bilibili.com/video/${match[1]}/?p=${part}`,
    };
  }

  function embedUrl(video) {
    const params = new URLSearchParams({
      bvid: video.bvid,
      p: String(video.part),
      autoplay: "1",
    });
    return `${PLAYER_URL}?${params.toString()}`;
  }

  function playlistYears(records) {
    const years = new Set();
    for (const record of records) {
      const songName = typeof record.song_name === "string" ? record.song_name.trim() : "";
      if (!songName || !record.primary_url) continue;
      const linkedVideo = parseVideoUrl(record.primary_url);
      if (linkedVideo && Number.isInteger(Number(record.year))) years.add(Number(record.year));
    }
    return [...years].sort((first, second) => second - first);
  }

  function playlistForYear(year, records) {
    const videos = new Map();
    for (const record of records) {
      if (Number(record.year) !== Number(year)) continue;
      const songName = typeof record.song_name === "string" ? record.song_name.trim() : "";
      if (!songName || !record.primary_url) continue;
      const linkedVideo = parseVideoUrl(record.primary_url);
      if (!linkedVideo) continue;
      const key = `${linkedVideo.bvid}:${linkedVideo.part}`;
      if (videos.has(key)) continue;
      const date = String(record.date ?? "").replace(/-/g, "");
      videos.set(key, {
        bvid: linkedVideo.bvid,
        part: linkedVideo.part,
        date,
        label: `${date} ${songName}`.trim(),
        songName,
        watchUrl: linkedVideo.watchUrl,
      });
    }
    return [...videos.values()].sort((first, second) => first.date.localeCompare(second.date) || first.part - second.part);
  }

  global.StagePlayer = { parseVideoUrl, embedUrl, playlistYears, playlistForYear };
})(globalThis);
