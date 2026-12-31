/* Pure geography quiz math, deterministic daily selection, scoring ranks, and adaptive difficulty. */
(() => {
  const EARTH_KM = 6371;
  const rad = (deg) => (deg * Math.PI) / 180;

  function kmBetween([lng1, lat1], [lng2, lat2]) {
    const a =
      Math.sin(rad(lat2 - lat1) / 2) ** 2 +
      Math.cos(rad(lat1)) * Math.cos(rad(lat2)) * Math.sin(rad(lng2 - lng1) / 2) ** 2;
    return 2 * EARTH_KM * Math.asin(Math.min(1, Math.sqrt(a)));
  }

  const polygonsOf = ({ geometry: { type, coordinates } }) => (type === "Polygon" ? [coordinates] : coordinates);

  function areaKm2(feature) {
    const ringArea = (ring) => {
      let sum = 0;
      for (let i = 1; i < ring.length; i++) {
        sum += rad(ring[i][0] - ring[i - 1][0]) * (2 + Math.sin(rad(ring[i][1])) + Math.sin(rad(ring[i - 1][1])));
      }
      return Math.abs(sum / 2) * EARTH_KM ** 2;
    };
    return polygonsOf(feature).reduce(
      (sum, [outer, ...holes]) => sum + ringArea(outer) - holes.reduce((s, h) => s + ringArea(h), 0),
      0
    );
  }

  // Point of the outline nearest to a position. Long straight borders are measured every half degree.
  function nearestOnOutline(feature, from) {
    let point = null;
    let km = Infinity;
    polygonsOf(feature)
      .flat()
      .forEach((ring) => {
        for (let i = 1; i < ring.length; i++) {
          const [ax, ay] = ring[i - 1];
          const [bx, by] = ring[i];
          const steps = Math.max(1, Math.ceil(Math.max(Math.abs(bx - ax), Math.abs(by - ay)) * 2));
          for (let n = 1; n <= steps; n++) {
            const at = [ax + ((bx - ax) * n) / steps, ay + ((by - ay) * n) / steps];
            const away = kmBetween(from, at);
            if (away < km) [point, km] = [at, away];
          }
        }
      });
    return { point, km };
  }

  function seededRandom(str) {
    let h = 2166136261;
    for (let i = 0; i < str.length; i++) h = Math.imul(h ^ str.charCodeAt(i), 16777619);
    return () => {
      h += 0x6d2b79f5;
      let t = Math.imul(h ^ (h >>> 15), 1 | h);
      t ^= t + Math.imul(t ^ (t >>> 7), 61 | t);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function pickDailyQuestions(items, dateStr, rounds = 5) {
    const rng = seededRandom(`picture-atlas-daily-${dateStr}`);
    const list = [...items];
    for (let i = list.length - 1; i > 0; i--) {
      const j = Math.floor(rng() * (i + 1));
      [list[i], list[j]] = [list[j], list[i]];
    }
    // Prefer distinct continents so every Daily Challenge tours the globe
    const picked = [];
    const seenCont = new Set();
    for (const item of list) {
      if (picked.length >= rounds) break;
      if (item.continent && !seenCont.has(item.continent)) {
        seenCont.add(item.continent);
        picked.push(item);
      }
    }
    for (const item of list) {
      if (picked.length >= rounds) break;
      if (!picked.includes(item)) picked.push(item);
    }
    return picked;
  }

  function shuffled(items, rng = Math.random) {
    const list = [...items];
    for (let i = list.length - 1; i > 0; i--) {
      const j = Math.floor(rng() * (i + 1));
      [list[i], list[j]] = [list[j], list[i]];
    }
    return list;
  }

  // From easy to hard where the items have a level: one question from each of ten groups, which get larger as they
  // get harder, so that the obscure ones come near the end. Else at random
  function pickQuestions(items, count = 10, rng = Math.random) {
    const list = shuffled(items, rng);
    if (!items[0]?.level || items.length <= count) return list.sort((a, b) => a.level - b.level || 0).slice(0, count);
    list.sort((a, b) => a.level - b.level);
    const from = (part) => Math.max(part, Math.round((part / count) ** 1.5 * list.length));
    return Array.from({ length: count }, (_, part) => list[from(part) + Math.floor(rng() * (from(part + 1) - from(part)))]);
  }

  const quizScoreKey = (set, mode) => (mode === "endless" ? `${set}|endless` : set);

  function quizRank(points, maxPoints) {
    const pct = maxPoints ? (points / maxPoints) * 100 : 0;
    if (pct >= 94) return "Master Cartographer";
    if (pct >= 84) return "World Explorer";
    if (pct >= 70) return "Seasoned Navigator";
    if (pct >= 52) return "Curious Traveler";
    if (pct >= 32) return "Armchair Wanderer";
    return "First-Time Voyager";
  }

  function endlessRank(survived, cleared) {
    if (cleared) return "Map Conqueror";
    if (survived >= 24) return "Endless Legend";
    if (survived >= 16) return "Master Cartographer";
    if (survived >= 10) return "World Explorer";
    if (survived >= 6) return "Seasoned Navigator";
    if (survived >= 3) return "Curious Traveler";
    return "First-Time Voyager";
  }

  function difficultyLabel(d) {
    return d < 0.28 ? "Easy" : d < 0.56 ? "Medium" : d < 0.8 ? "Hard" : "Expert";
  }

  function endlessBankKm(scaleKm, slug, set) {
    if (slug === "all-world" || set === "favorites" || set === "photo-favorites" || set === "photo:world:all-world") return 10000;
    return Math.max(500, Math.round((scaleKm * 12) / 500) * 500);
  }

  function endlessSafeKm(scaleKm, bankStart) {
    return bankStart >= 10000 ? 250 : Math.max(25, Math.round(scaleKm * 0.25));
  }

  function sortPoolByDifficulty(items) {
    return [...items].sort((a, b) => {
      if (a.notability != null && b.notability != null && a.notability !== b.notability) return b.notability - a.notability;
      if (a.level != null && b.level != null && a.level !== b.level) return a.level - b.level;
      if (a.km2 != null && b.km2 != null && a.km2 !== b.km2) return b.km2 - a.km2;
      return 0;
    });
  }

  function pickNextAdaptive(run, rng = Math.random) {
    const remaining = run.pool.filter((item) => !run.used.has(item.name));
    if (!remaining.length) return null;
    const center = Math.round(run.difficulty * (remaining.length - 1));
    const spread = Math.max(2, Math.round(remaining.length * 0.18));
    const lo = Math.max(0, center - spread);
    const hi = Math.min(remaining.length - 1, center + spread);
    const pick = remaining[lo + Math.floor(rng() * (hi - lo + 1))];
    run.used.add(pick.name);
    return pick;
  }

  function quizPipClass(pts) {
    return pts >= 90 ? "is-gold" : pts >= 60 ? "is-good" : pts >= 25 ? "is-ok" : "is-miss";
  }

  function quizPipsHtml(answers, total, activeIdx) {
    return `<div class="quiz-pips" aria-hidden="true">${Array.from({ length: total }, (_, i) => {
      const cls = i < answers.length ? quizPipClass(answers[i].points) : i === activeIdx ? "is-now" : "";
      return `<span class="quiz-pip ${cls}"></span>`;
    }).join("")}</div>`;
  }

  globalThis.QuizLogic = {
    EARTH_KM,
    kmBetween,
    polygonsOf,
    areaKm2,
    nearestOnOutline,
    seededRandom,
    pickDailyQuestions,
    shuffled,
    pickQuestions,
    quizScoreKey,
    quizRank,
    endlessRank,
    difficultyLabel,
    endlessBankKm,
    endlessSafeKm,
    sortPoolByDifficulty,
    pickNextAdaptive,
    quizPipClass,
    quizPipsHtml,
  };
})();
