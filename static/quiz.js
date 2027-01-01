/* Interactive geography & photo quiz controller (Daily, 10 Rounds, Endless km).
   Pure math/scoring lives in static/quiz-logic.js; this module owns quiz UI, map overlays, and persistence. */
(() => {
  globalThis.createQuizController = function createQuizController(ctx) {
    const {
      CAPITALS_URL,
      PHOTO_QUIZ_URL,
      SPLIT_COUNTRIES,
      MOBILE_QUERY,
      NO_FEATURES,
      appShell,
      state,
      escapeHtml,
      fetchJson,
      fetchStoredPhotos,
      goTo,
      ensureAtlasBordersLoaded,
      knownPhoto,
      tagInfo,
      findIdsInView,
      getFilteredLandmarks,
      computeRegionLabelGeoJson,
      findFeatureAt,
      outerRings,
      setSourceData,
      isLightBasemap,
      spinsGlobe,
      regionCamera,
      applySidebar,
      setOptionsOpen,
      setOrbiting,
      stopTour,
      stopSpeaking,
      stopAnthem,
      update3DButton,
      updateBordersAndOverlays,
      renderDetailCard,
      renderAll,
      savePrefs,
      showLoadError,
    } = ctx;

    let quiz = null;
    const quizRunning = () => Boolean(quiz) && quiz.phase !== "setup";

  /* ---------------- QUIZ ---------------- */

  const QUIZ_QUESTIONS = 10;
  // Quizzes about places, and what to do when there are fewer than three
  const PLACE_QUIZZES = {
    view: "There are not enough places on screen. Move the map, or clear the filters.",
    favorites: "Save at least 3 landmarks as favorites first: open a place and press the heart beside its name.",
    "photo-view": "There are not enough places with photos on screen. Move the map, or clear the filters.",
    "photo-favorites": "Save at least 3 landmarks with photos as favorites first.",
  };
  const QUIZ_VIEW_PLACES = 40; // only the best known places on screen are asked
  const QUIZ_SCORES_KEY = "picture_atlas_quiz_scores_v1";
  const QUIZ_DAILY_KEY = "picture_atlas_daily_v1";
  const DAILY_ROUNDS = 5;
  const quizBtn = document.getElementById("quizBtn");
  const quizPanel = document.getElementById("quizPanel");
  const quizLightbox = document.getElementById("quizLightbox");
  const quizLightboxImg = quizLightbox?.querySelector("img");
  const quizLightboxClose = document.getElementById("quizLightboxClose");
  const hiResPhoto = (url) => (url ? url.replace("/330px-", "/960px-") : url);
  let photoQuizPromise = null;
  let preferredQuizMode = null;
  let quizAudioCtx = null;

  function playQuizTone(kind) {
    if (!state.quizSound) return;
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      quizAudioCtx ||= new Ctx();
      if (quizAudioCtx.state === "suspended") quizAudioCtx.resume();
      const now = quizAudioCtx.currentTime;
      const notes =
        kind === "fanfare"
          ? [[523.25, 0, 0.13], [659.25, 0.09, 0.13], [783.99, 0.18, 0.14], [1046.5, 0.28, 0.28]]
          : kind === "gold"
          ? [[523.25, 0, 0.11], [659.25, 0.08, 0.12], [783.99, 0.16, 0.22]]
          : kind === "good"
          ? [[587.33, 0, 0.1], [783.99, 0.09, 0.18]]
          : kind === "ok"
          ? [[493.88, 0, 0.15]]
          : [[246.94, 0, 0.13], [196.0, 0.1, 0.2]];
      notes.forEach(([freq, offset, dur]) => {
        const osc = quizAudioCtx.createOscillator();
        const gain = quizAudioCtx.createGain();
        osc.type = kind === "miss" ? "triangle" : "sine";
        osc.frequency.setValueAtTime(freq, now + offset);
        gain.gain.setValueAtTime(0.0001, now + offset);
        gain.gain.exponentialRampToValueAtTime(kind === "miss" ? 0.055 : 0.07, now + offset + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + offset + dur);
        osc.connect(gain);
        gain.connect(quizAudioCtx.destination);
        osc.start(now + offset);
        osc.stop(now + offset + dur + 0.02);
      });
    } catch (_) {}
  }

  function localDateIso(daysOffset = 0) {
    const d = new Date();
    d.setDate(d.getDate() + daysOffset);
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
  }

  function readDailyState() {
    try {
      return JSON.parse(localStorage.getItem(QUIZ_DAILY_KEY) || "{}") || {};
    } catch (_) {
      return {};
    }
  }

  function dailyStreakNow(daily = readDailyState()) {
    const today = localDateIso(0);
    const yest = localDateIso(-1);
    return daily.lastDate === today || daily.lastDate === yest ? daily.streak || 0 : 0;
  }

  function recordDailyScore(dateStr, points, exact, answers) {
    const daily = readDailyState();
    const results = daily.results || {};
    const already = Boolean(results[dateStr]);
    const emojis = answers.map((a) => (a.points >= 90 ? "🟨" : a.points >= 60 ? "🟩" : a.points >= 25 ? "🟧" : "⬜")).join("");
    const scores = answers.map((a) => a.points);
    if (!already) {
      const yest = localDateIso(-1);
      const streak = daily.lastDate === yest ? (daily.streak || 0) + 1 : 1;
      daily.streak = streak;
      daily.bestStreak = Math.max(daily.bestStreak || 0, streak);
      daily.lastDate = dateStr;
      results[dateStr] = { points, exact, total: answers.length, emojis, scores };
      daily.results = results;
      try {
        localStorage.setItem(QUIZ_DAILY_KEY, JSON.stringify(daily));
      } catch (_) {}
    }
    return { official: !already, saved: results[dateStr], streak: daily.streak || 1, bestStreak: daily.bestStreak || 1 };
  }

  const {
    kmBetween,
    polygonsOf,
    areaKm2,
    nearestOnOutline,
    pickDailyQuestions: _pickDailyQuestions,
    pickQuestions: _pickQuestions,
    quizScoreKey,
    quizRank,
    endlessRank,
    difficultyLabel,
    endlessBankKm,
    endlessSafeKm,
    sortPoolByDifficulty,
    pickNextAdaptive,
    quizPipsHtml,
  } = QuizLogic;
  const pickDailyQuestions = (items, dateStr) => _pickDailyQuestions(items, dateStr, DAILY_ROUNDS);
  const pickQuestions = (items) => _pickQuestions(items, QUIZ_QUESTIONS);

  function loadPhotoQuizIds() {
    photoQuizPromise ||= fetchJson(PHOTO_QUIZ_URL).catch(() => {
      photoQuizPromise = null;
      return null;
    });
    return photoQuizPromise;
  }

  function openQuizLightbox(src, fallbackSrc) {
    if (!quizLightbox || !quizLightboxImg || !src) return;
    quizLightboxImg.onerror = () => {
      if (fallbackSrc && quizLightboxImg.src !== fallbackSrc) quizLightboxImg.src = fallbackSrc;
      else closeQuizLightbox();
    };
    quizLightboxImg.src = src;
    quizLightbox.classList.remove("hidden");
  }

  function closeQuizLightbox() {
    if (!quizLightbox) return;
    quizLightbox.classList.add("hidden");
    if (quizLightboxImg) quizLightboxImg.removeAttribute("src");
  }

  quizLightbox?.addEventListener("click", (e) => {
    if (e.target === quizLightbox || e.target === quizLightboxClose) closeQuizLightbox();
  });

  function readQuizScores() {
    try {
      return JSON.parse(localStorage.getItem(QUIZ_SCORES_KEY) || "{}") || {};
    } catch (_) {
      return {};
    }
  }

  function recordQuizScore(set, mode, { points, exact, total, survived, avgKm }) {
    const key = quizScoreKey(set, mode);
    const scores = readQuizScores();
    const prev = scores[key] || { best: -1, plays: 0, top: [] };
    const metric = mode === "endless" ? survived : points;
    const isNewBest = metric > prev.best;
    const todayStr = new Date().toLocaleDateString("en-GB", { day: "numeric", month: "short" });
    const runId = Date.now();
    const entry =
      mode === "endless"
        ? { id: runId, survived, exact, points, avgKm: Math.round(avgKm), date: todayStr }
        : { id: runId, points, exact, total, date: todayStr };
    const top = [...(prev.top || []), entry]
      .sort((a, b) => (mode === "endless" ? b.survived - a.survived || b.points - a.points : b.points - a.points || b.exact - a.exact))
      .slice(0, 5);
    const next = {
      best: Math.max(prev.best, metric),
      plays: (prev.plays || 0) + 1,
      top,
    };
    scores[key] = next;
    try {
      localStorage.setItem(QUIZ_SCORES_KEY, JSON.stringify(scores));
    } catch (_) {}
    return { ...next, isNewBest: prev.plays > 0 && isNewBest, firstRun: prev.plays === 0, runId };
  }

  function quizSetLabel(set) {
    if (set === "photo:world:all-world") return "World Photo Quiz";
    if (set === "photo-view") return "Photo Quiz (on screen)";
    if (set === "photo-favorites") return "Photo Quiz (favorites)";
    if (set === "view") return "Places on screen";
    if (set === "favorites") return "Favorite places";
    const [kind, atlas, slug] = set.split(":");
    if (kind === "regions") return `Regions of ${atlas === "us" || atlas === "uk" ? "the " : ""}${SPLIT_COUNTRIES[atlas] || atlas}`;
    const area = slug === "all-world" ? "the World" : CONTINENTS.find((c) => `group-${c.toLowerCase().replace(" ", "-")}` === slug) || slug;
    return `${kind === "capitals" ? "Capitals" : "Countries"} of ${area}`;
  }

  const ADJECTIVE = {
    australia: "Australian", brazil: "Brazilian", canada: "Canadian", china: "Chinese", france: "French",
    germany: "German", india: "Indian", indonesia: "Indonesian", iran: "Iranian", italy: "Italian",
    japan: "Japanese", mexico: "Mexican", russia: "Russian", spain: "Spanish", turkey: "Turkish",
    uk: "UK", us: "US", Africa: "African", Asia: "Asian", Europe: "European",
    "North America": "North American", "South America": "South American", Oceania: "Oceanian",
  };

  function quizVerdict(run) {
    const { set, points, questions, answers } = run;
    const pct = questions.length ? points / questions.length : 0;
    const [kind, atlas, slug] = set.split(":");
    const bestAns = [...answers].sort((a, b) => b.points - a.points || a.km - b.km)[0];
    const worstAns = [...answers].sort((a, b) => a.points - b.points || b.km - a.km)[0];

    let lead = "";
    if (kind === "regions") {
      const adj = ADJECTIVE[atlas] || SPLIT_COUNTRIES[atlas] || atlas;
      lead = pct >= 82 ? `You really know your ${adj} geography!` : pct >= 58 ? `Solid knowledge of ${adj} regions.` : `Good warm-up across ${SPLIT_COUNTRIES[atlas] || atlas}.`;
    } else if ((kind === "countries" || kind === "capitals") && slug !== "all-world") {
      const cont = CONTINENTS.find((c) => `group-${c.toLowerCase().replace(" ", "-")}` === slug);
      const adj = ADJECTIVE[cont] || cont || "world";
      const noun = kind === "capitals" ? "capitals" : "geography";
      lead = pct >= 82 ? `You know your ${adj} ${noun} cold!` : pct >= 58 ? `Nice instincts across ${cont || "the map"}.` : `Plenty of corners of ${cont || "the map"} left to discover.`;
    } else {
      const byCont = new Map();
      answers.forEach((a) => {
        const c = a.question.continent;
        if (!c) return;
        const arr = byCont.get(c) || [];
        arr.push(a.points);
        byCont.set(c, arr);
      });
      const rankedCont = [...byCont.entries()]
        .filter(([, arr]) => arr.length >= 2)
        .map(([c, arr]) => [c, Math.round(arr.reduce((s, n) => s + n, 0) / arr.length)])
        .sort((a, b) => b[1] - a[1]);
      if (rankedCont.length && rankedCont[0][1] >= 75) {
        lead = `Sharpest in ${rankedCont[0][0]} (avg ${rankedCont[0][1]} pts).`;
      } else {
        lead = pct >= 82 ? "Impressive eye for world landmarks!" : pct >= 58 ? "Strong run across the globe." : "Tough set - try clicking photos to zoom in or using a hint.";
      }
    }

    const detail = bestAns && bestAns.points >= 70
      ? ` Closest: ${bestAns.question.name} (${bestAns.exact ? "spot on!" : distanceText(bestAns.km)}).`
      : worstAns && worstAns.km > 100
      ? ` Trickiest: ${worstAns.question.name} (${distanceText(worstAns.km)} away).`
      : "";
    return `${lead}${detail}`;
  }

  function quizShareText(run) {
    if (run.mode === "daily") {
      const emojis = run.answers.map((a) => (a.points >= 90 ? "🟨" : a.points >= 60 ? "🟩" : a.points >= 25 ? "🟧" : "⬜")).join("");
      const nums = `[${run.answers.map((a) => a.points).join(", ")}]`;
      const maxPts = run.questions.length * 100;
      const dayLabel = new Date().toLocaleDateString("en-GB", { day: "numeric", month: "short" });
      const streakStr = run.dailyRecord?.streak >= 2 ? ` · 🔥${run.dailyRecord.streak}` : "";
      return `Picture Atlas Daily · ${dayLabel}\n${run.points}/${maxPts.toLocaleString("en")} (${quizRank(run.points, maxPts)})${streakStr}\n${emojis}\n${nums}\nhttps://pictureatlas.org/quiz`;
    }
    if (run.mode === "endless") {
      const tail = run.answers.slice(-20);
      const emojis = tail.map((a) => (a.bust ? "🟥" : a.safe ? "🟨" : a.points >= 60 ? "🟩" : "🟧")).join("");
      const nums = `[${tail.map((a) => a.points).join(", ")}]`;
      const survived = run.answers.filter((a) => !a.bust).length;
      const cleared = run.cleared ? " (Cleared!)" : "";
      return `Picture Atlas · ${quizSetLabel(run.set)} (Endless ${run.bankStart.toLocaleString("en")} km)\nSurvived ${survived} ${survived === 1 ? "round" : "rounds"}${cleared} (${endlessRank(survived, run.cleared)})\n${emojis}\n${nums}\nhttps://pictureatlas.org/quiz`;
    }
    const emojis = run.answers.map((a) => (a.points >= 90 ? "🟨" : a.points >= 60 ? "🟩" : a.points >= 25 ? "🟧" : "⬜")).join("");
    const nums = `[${run.answers.map((a) => a.points).join(", ")}]`;
    const maxPts = run.questions.length * 100;
    return `Picture Atlas · ${quizSetLabel(run.set)}\n${run.points}/${maxPts.toLocaleString("en")} (${quizRank(run.points, maxPts)})\n${emojis}\n${nums}\nhttps://pictureatlas.org/quiz`;
  }
  const CONTINENTS = ["Africa", "Asia", "Europe", "North America", "Oceania", "South America"];
  // Not asked: Antarctica, disputed areas, and regions an ocean away from the rest of their country
  const QUIZ_SKIP = new Set(["antarctica", "siachen-glacier", "guadeloupe", "martinique", "french-guiana", "reunion", "mayotte"]);
  // The map shortens long names
  const FULL_WORDS = {
    "Barb.": "Barbuda", "Dem.": "Democratic", "Eq.": "Equatorial", "Fr.": "French", "Gren.": "the Grenadines",
    "Herz.": "Herzegovina", "Is.": "Islands", "N.": "Northern", "Rep.": "Republic", "S.": "South", "Vin.": "Vincent", "W.": "Western",
  };
  const FULL_NAMES = { congo: "Republic of the Congo", "dem-rep-congo": "Democratic Republic of the Congo" };
  const fullName = ({ slug, name }) =>
    state.atlas === "world" ? FULL_NAMES[slug] || name.replace(/\b\w+\./g, (word) => FULL_WORDS[word] || word) : name;

  // After each guess, show a brief animated feedback border before moving to the next question
  const QUIZ_LOOK_MS = 1600; // time to inspect the answer on the map before zooming back out
  const QUIZ_REVEAL_MS = 1600; // feedback border duration before auto-advancing
  const QUIZ_PAUSE_MS = 320; // ignore accidental double clicks right after answering
  let quizAreaTimer = null;
  let quizRevealTimer = null;
  let quizMarkers = [];
  let quizHiddenLayers = [];
  let capitalsPromise = null;

  function loadCapitals() {
    capitalsPromise ||= fetchJson(CAPITALS_URL).catch((e) => {
      capitalsPromise = null; // try again next time
      throw e;
    });
    return capitalsPromise;
  }

  // Everything that can be asked, and how many km off costs about two thirds of the points
  function quizPool(kind, slug, borders, capitals) {
    const areas = borders
      .filter((f) => slug === state.meta.allSlug || slug === `group-${f.properties.nation.toLowerCase().replaceAll(" ", "-")}`)
      .map((feature) => ({ feature, name: fullName(feature.properties), continent: feature.properties.nation || "", km2: areaKm2(feature) }));
    // Leave out what is too small to click
    const smallest = state.atlas === "world" ? 2000 : 0.00005 * areas.reduce((sum, a) => sum + a.km2, 0);
    const clickable = areas.filter((a) => a.km2 >= smallest && !QUIZ_SKIP.has(a.feature.properties.slug));
    const sizes = clickable.map((a) => a.km2).sort((a, b) => a - b);
    const scaleKm = 1.5 * Math.sqrt(sizes[Math.floor(sizes.length / 2)]);
    if (kind !== "capitals") return { items: clickable, scaleKm };
    const items = capitals.flatMap((city) => {
      const country = areas.find((a) => a.feature.properties.slug === city.country);
      return country ? [{ ...country, name: city.name, country: country.name, city: [city.lng, city.lat], level: city.level }] : [];
    });
    return { items, scaleKm };
  }

  function quizSetOptions() {
    const places = (kind) =>
      [["all-world", "the world"], ...CONTINENTS.map((name) => [`group-${name.toLowerCase().replace(" ", "-")}`, name])]
        .map(([slug, name]) => `<option value="${kind}:world:${slug}">${kind === "capitals" ? "Capitals" : "Countries"} of ${name}</option>`)
        .join("");
    const regions = Object.entries(SPLIT_COUNTRIES).map(([atlas, name]) => `<option value="regions:${atlas}:all-${atlas}">Regions of ${atlas === "us" || atlas === "uk" ? "the " : ""}${name}</option>`);
    const favCount = ctx.getFavorites().filter((place) => !Favorites.isArea(place)).length;
    const favPhotoCount = ctx.getFavorites().filter((place) => !Favorites.isArea(place) && place.photo).length;
    return `<optgroup label="Photo quiz (guess from photo)">
        <option value="photo:world:all-world">World famous landmarks</option>
        <option value="photo-view">Places on screen now</option>
        <option value="photo-favorites">My favorites (${favPhotoCount})</option>
      </optgroup>
      <optgroup label="Places">
        <option value="view">Places on screen now</option>
        <option value="favorites">My favorites (${favCount})</option>
      </optgroup>
      <optgroup label="Countries">${places("countries")}</optgroup>
      <optgroup label="Capitals">${places("capitals")}</optgroup>
      <optgroup label="Regions of a country">${regions.join("")}</optgroup>`;
  }

  // What can be asked in a quiz about places
  function quizPlaces(set) {
    const ask = (place, where, photo, extra = {}) => ({
      name: place.name,
      where,
      photo,
      city: [place.lng, place.lat],
      feature: null,
      continent: extra.continent || "",
      year: extra.year || "",
      category: extra.category || "",
      note: extra.note || "",
      notability: extra.notability || 0,
    });
    const needPhoto = set.startsWith("photo");
    let places;
    if (set === "favorites" || set === "photo-favorites") {
      places = ctx.getFavorites()
        .filter((place) => !Favorites.isArea(place))
        .map((place) => ask(place, [place.region, place.country].filter(Boolean).join(", "), place.photo, { year: place.year || "", note: place.text || "" }));
    } else if (ctx.isRoundMap() || !ctx.getMap()) {
      return [];
    } else {
      const ids = findIdsInView();
      places = getFilteredLandmarks(true)
        .filter((item) => ids.has(item.id) && (!needPhoto || (knownPhoto(item)?.img && PhotoAddress.labelOf(knownPhoto(item).img) === "Photo")))
        .sort((a, b) => b.notability - a.notability)
        .slice(0, QUIZ_VIEW_PLACES)
        .map((item) =>
          ask(item, state.atlas === "vegas" ? "" : item.regionName, knownPhoto(item)?.img, {
            continent: state.atlas === "world" ? item.groupName || "" : "",
            year: item.yearDisplay || "",
            category: tagInfo(item).text || "",
            note: (item.condition || "").replace(/\s*—\s*/g, " - "),
            notability: item.notability || 0,
          })
        );
    }
    const names = new Set(); // "Where is Hyde Park?" has one answer
    return places.filter(({ name, city, photo }) => (!needPhoto || photo) && Math.abs(city[1]) < 85 && !names.has(name) && names.add(name));
  }

  // Frame around the places, with room to spare, so that its edges do not give the outer ones away
  function placeBounds(items) {
    const [[west, south], [east, north]] = quizBounds(items, null, [-85, 85]);
    const padLat = Math.max(0.002, (north - south) * 0.15);
    const padLng = Math.max(0.002, (east - west) * 0.15);
    const wide = east - west + 2 * padLng > 340;
    return [[wide ? -168 : west - padLng, Math.max(-82, south - padLat)], [wide ? 180 : east + padLng, Math.min(84, north + padLat)]];
  }

  function openQuizSetup(forceMode = null) {
    const set = quiz?.set || (state.atlas in SPLIT_COUNTRIES ? `regions:${state.atlas}:all-${state.atlas}` : "photo:world:all-world");
    const todayDone = Boolean(readDailyState().results?.[localDateIso(0)]);
    const mode = forceMode || quiz?.mode || preferredQuizMode || (todayDone ? "classic" : "daily");
    stopQuiz();
    setOptionsOpen(false);
    quiz = { phase: "setup", set, mode };
    renderQuiz();
  }

  async function startQuiz(set, mode = quiz?.mode || preferredQuizMode || "classic") {
    preferredQuizMode = mode === "endless" ? "endless" : mode === "daily" ? "daily" : "classic";
    const isDaily = preferredQuizMode === "daily";
    const effectiveSet = isDaily ? "photo:world:all-world" : set;
    const photoOnly = effectiveSet.startsWith("photo");
    const isViewSet = effectiveSet === "view" || effectiveSet === "photo-view";
    const isFavSet = effectiveSet === "favorites" || effectiveSet === "photo-favorites";
    const places = PLACE_QUIZZES[effectiveSet] && ((quizRunning() && quiz.places) || quizPlaces(effectiveSet)); // the same ones when played again
    if (places?.length < 3) {
      quiz = { phase: "setup", set: effectiveSet, mode: preferredQuizMode, note: isViewSet && ctx.isRoundMap() ? "This one does not work on the round map." : PLACE_QUIZZES[effectiveSet] };
      renderQuiz();
      return;
    }
    const [kind, atlas, slug] = isViewSet ? ["view", state.atlas, state.region.slug] : isFavSet ? ["favorites", "world", "all-world"] : effectiveSet.split(":");
    ctx.clearCountryCard();
    renderDetailCard();
    const run = { places, photoOnly, mode: preferredQuizMode, dailyDate: isDaily ? localDateIso(0) : null, phase: "loading", set: effectiveSet, was3D: quizRunning() ? quiz.was3D : state.is3D };
    quiz = run;
    if (state.orbiting) setOrbiting(false);
    stopTour();
    // Flat, with north up: a drag then moves the map, and nobody gets lost
    state.is3D = false;
    update3DButton();
    state.sheetOpen = false;
    appShell.classList.add("quiz-on");
    stopSpeaking();
    stopAnthem();
    applySidebar();
    ctx.getMap()?.resize();
    renderQuiz();
    let capitals = null;
    let curatedIds = null;
    try {
      [capitals, , , , curatedIds] = await Promise.all([
        kind === "capitals" ? loadCapitals() : null,
        kind === "view" ? null : goTo(atlas, slug),
        ensureAtlasBordersLoaded(atlas, true),
        kind === "photo" ? fetchStoredPhotos(atlas, slug) : null,
        kind === "photo" ? loadPhotoQuizIds() : null,
      ]);
    } catch (e) {
      if (quiz === run) stopQuiz();
      showLoadError(e, () => startQuiz(set));
      return;
    }
    if (quiz !== run) return;
    const borders = atlas === "vegas" ? [] : state.bordersByAtlas.get(atlas)?.features;
    if (state.atlas !== atlas || state.region?.slug !== slug || !borders) {
      stopQuiz();
      showLoadError(new Error("Quiz map not loaded"), () => startQuiz(set));
      return;
    }
    if (kind === "view") {
      state.selectedId = null;
      renderAll(); // without the pins and photos
    }
    let resolvedPlaces = places;
    if (kind === "photo") {
      const allow = Array.isArray(curatedIds) && curatedIds.length ? new Set(curatedIds) : null;
      const seen = new Set();
      resolvedPlaces = [...(state.landmarks || [])]
        .filter((item) => (!allow || allow.has(item.id)) && Math.abs(item.lat) < 85 && knownPhoto(item)?.img && PhotoAddress.labelOf(knownPhoto(item).img) === "Photo" && !seen.has(item.name) && seen.add(item.name))
        .sort((a, b) => b.notability - a.notability)
        .slice(0, allow ? 260 : 180)
        .map((item) => ({
          name: item.name,
          where: item.regionName,
          continent: item.groupName || "",
          year: item.yearDisplay || "",
          category: tagInfo(item).text || "",
          note: (item.condition || "").replace(/\s*—\s*/g, " - "),
          notability: item.notability || 0,
          photo: knownPhoto(item).img,
          city: [item.lng, item.lat],
          feature: null,
        }));
      run.places = resolvedPlaces;
    }
    const { items, scaleKm } = resolvedPlaces ? { items: resolvedPlaces, scaleKm: 0 } : quizPool(kind, slug, borders, capitals);
    if (!items.length) {
      stopQuiz();
      showLoadError(new Error("Quiz data not loaded"), () => startQuiz(set, mode));
      return;
    }
    const bounds = kind === "photo" ? quizBounds(items, slug) : resolvedPlaces ? placeBounds(items) : quizBounds(items, slug);
    const heightKm = 111 * (bounds[1][1] - bounds[0][1]);
    const finalScale = Math.max(scaleKm, heightKm / (resolvedPlaces ? 8 : 10));
    const isEndless = run.mode === "endless";
    const bankStart = isEndless ? endlessBankKm(finalScale, slug, effectiveSet) : 0;
    const safeKm = isEndless ? endlessSafeKm(finalScale, bankStart) : 0;
    Object.assign(run, {
      borders,
      bounds,
      scaleKm: finalScale,
      pool: isEndless ? sortPoolByDifficulty(items) : null,
      used: isEndless ? new Set() : null,
      difficulty: 0.15,
      bankStart,
      bankKm: bankStart,
      safeKm,
      skipsLeft: isEndless ? 2 : 0,
      skippedNote: "",
      cleared: false,
      questions: isEndless ? [] : run.mode === "daily" ? pickDailyQuestions(items, run.dailyDate) : pickQuestions(items),
      at: -1,
      points: 0,
      exact: 0,
      streak: 0,
      bestStreak: 0,
      hintLevel: 0,
      answers: [],
    });
    applyQuizToMap();
    nextQuestion();
  }

  function finishQuizRun() {
    quiz.phase = "done";
    if (!quiz.recorded) {
      const avgKm = quiz.answers.length ? quiz.answers.reduce((s, a) => s + a.km, 0) / quiz.answers.length : 0;
      const survived = quiz.answers.filter((a) => !a.bust).length;
      if (quiz.mode === "daily") {
        quiz.dailyRecord = recordDailyScore(quiz.dailyDate, quiz.points, quiz.exact, quiz.answers);
        quiz.recorded = { isNewBest: quiz.dailyRecord.official, top: [] };
      } else {
        quiz.recorded = recordQuizScore(quiz.set, quiz.mode, {
          points: quiz.points,
          exact: quiz.exact,
          total: quiz.questions.length,
          survived,
          avgKm,
        });
      }
      if (quiz.recorded?.isNewBest || quiz.cleared) playQuizTone("fanfare");
    }
  }

  function clearQuizFeedbackBorder() {
    clearTimeout(quizRevealTimer);
    quizRevealTimer = null;
    quizPanel.classList.remove("quiz-fb", "quiz-fb-static", "quiz-fb-gold", "quiz-fb-good", "quiz-fb-ok", "quiz-fb-miss");
  }

  function nextQuestion() {
    closeQuizLightbox();
    clearQuizFeedbackBorder();
    quiz.at += 1;
    quiz.hintLevel = 0;
    if (quiz.mode === "endless") {
      if (quiz.bankKm <= 0) {
        finishQuizRun();
      } else {
        const nextItem = pickNextAdaptive(quiz);
        if (!nextItem) {
          quiz.cleared = true;
          finishQuizRun();
        } else {
          quiz.questions.push(nextItem);
          quiz.phase = "ask";
        }
      }
    } else if (quiz.at < quiz.questions.length) {
      quiz.phase = "ask";
    } else {
      finishQuizRun();
    }
    drawQuizAnswer();
    clearTimeout(quizAreaTimer);
    showQuizArea();
    renderQuiz();
  }

  function skipQuizQuestion() {
    if (!quiz || quiz.phase !== "ask" || quiz.mode !== "endless" || quiz.skipsLeft <= 0) return;
    const skipped = quiz.questions[quiz.at];
    quiz.skipsLeft -= 1;
    quiz.difficulty = Math.max(0, quiz.difficulty - 0.08);
    quiz.skippedNote = `Skipped ${skipped.name}${skipped.where ? ` (${skipped.where})` : ""} - 0 km lost`;
    quiz.questions.pop();
    quiz.at -= 1;
    nextQuestion();
  }

  // West, south, east and north of the main piece of land
  function mainBox(feature) {
    const boxes = outerRings(feature).map((ring) => {
      const lngs = ring.map((pt) => pt[0]);
      const lats = ring.map((pt) => pt[1]);
      return [Math.min(...lngs), Math.min(...lats), Math.max(...lngs), Math.max(...lats)];
    });
    return boxes.reduce((a, b) => ((b[2] - b[0]) * (b[3] - b[1]) > (a[2] - a[0]) * (a[3] - a[1]) ? b : a));
  }

  // Frame around everything that can be asked, so that no answer lies out of view
  function quizBounds(items, slug, [lowest, highest] = [-56, 74]) {
    if (slug === "all-world") return [[-168, -56], [180, 76]];
    const boxes = items
      .filter(({ feature, city }) => city || slug !== "group-europe" || feature.properties.slug !== "russia") // would shrink Europe
      .map(({ feature, city }) => (city ? [...city, ...city] : mainBox(feature)));
    // The Pacific islands lie on both sides of the date line
    const frame = (shift) => {
      const moved = boxes.map(([w, s, e, n]) => (shift && w < 0 ? [w + 360, s, e + 360, n] : [w, s, e, n]));
      const edge = (pick, i) => pick(...moved.map((box) => box[i]));
      return [[edge(Math.min, 0), Math.max(lowest, edge(Math.min, 1))], [edge(Math.max, 2), Math.min(highest, edge(Math.max, 3))]];
    };
    const [plain, shifted] = [frame(false), frame(true)];
    return shifted[1][0] - shifted[0][0] < plain[1][0] - plain[0][0] ? shifted : plain;
  }

  function showQuizArea() {
    if (!quizRunning() || !quiz.bounds) return;
    const side = MOBILE_QUERY.matches ? 14 : 60;
    const bottom = quiz.phase === "done" ? 340 : quiz.photoOnly ? 320 : 215;
    ctx.getMap().fitBounds(quiz.bounds, { padding: { top: 60, bottom, left: side, right: side }, pitch: 0, bearing: 0, duration: 700 });
  }

  // The same place in the copy of the world on screen
  const nearView = ([lng, lat]) => [lng - 360 * Math.round((lng - ctx.getMap().getCenter().lng) / 360), lat];

  function frameQuizReveal(ans) {
    if (!ctx.getMap() || !ans?.from || !ans?.to) return;
    if (ans.bust || ans.km > Math.max(3800, quiz.scaleKm * 3.2)) return;
    const [fx, fy] = ans.from;
    const [tx, ty] = [ans.to[0] - 360 * Math.round((ans.to[0] - fx) / 360), ans.to[1]];
    const west = Math.min(fx, tx);
    const east = Math.max(fx, tx);
    const south = Math.min(fy, ty);
    const north = Math.max(fy, ty);
    const padX = Math.max(1.2, (east - west) * 0.45);
    const padY = Math.max(0.8, (north - south) * 0.45);
    const side = MOBILE_QUERY.matches ? 24 : 80;
    ctx.getMap().fitBounds(
      [
        [west - padX, Math.max(-82, south - padY)],
        [east + padX, Math.min(84, north + padY)],
      ],
      { padding: { top: 80, bottom: 265, left: side, right: side }, maxZoom: 6.2, pitch: 0, bearing: 0, duration: 550 }
    );
  }

  function answerQuestion({ lng, lat }) {
    if (quiz.phase === "reveal") {
      if (performance.now() - (quiz.answeredAt ?? -Infinity) >= QUIZ_PAUSE_MS) nextQuestion();
      return;
    }
    if (quiz.phase !== "ask") return;
    if (performance.now() - (quiz.answeredAt ?? -Infinity) < QUIZ_PAUSE_MS) {
      return;
    }
    const from = [lng, lat];
    const question = quiz.questions[quiz.at];
    const { feature, city } = question;
    let to = city;
    let km = city ? kmBetween(from, city) : 0;
    let exact = city ? km <= quiz.scaleKm * 0.1 : findFeatureAt({ features: [feature] }, { lng, lat }) !== undefined;
    if (!city && !exact) ({ point: to, km } = nearestOnOutline(feature, from));
    const rawPoints = exact ? 100 : Math.min(95, Math.round(100 * Math.exp(-km / quiz.scaleKm)));
    const mult = quiz.mode === "endless" ? 1 : quiz.hintLevel === 1 ? 0.85 : quiz.hintLevel >= 2 ? 0.65 : 1;
    const points = Math.round(rawPoints * mult);
    const clicked = findFeatureAt({ features: quiz.borders }, { lng, lat });
    let safe = false;
    let deltaKm = 0;
    let capped = false;
    let bust = false;
    let checkpoint = null;
    if (quiz.mode === "endless") {
      quiz.skippedNote = "";
      if (exact || km <= quiz.safeKm) {
        safe = true;
        if (exact) {
          const bonus = Math.round(quiz.bankStart * 0.025);
          deltaKm = Math.min(bonus, quiz.bankStart - quiz.bankKm);
          quiz.bankKm = Math.min(quiz.bankStart, quiz.bankKm + bonus);
        }
      } else {
        const maxLoss = Math.round(quiz.bankStart * 0.45);
        const rawLoss = Math.round(km);
        const loss = Math.min(rawLoss, maxLoss);
        capped = rawLoss > maxLoss;
        deltaKm = -loss;
        quiz.bankKm = Math.max(0, quiz.bankKm - loss);
        bust = quiz.bankKm <= 0;
      }
      if (!bust) {
        const survivedNow = quiz.answers.filter((a) => !a.bust).length + 1;
        if (survivedNow % 5 === 0) {
          const refill = Math.round(quiz.bankStart * 0.15);
          const gainedKm = Math.min(refill, quiz.bankStart - quiz.bankKm);
          quiz.bankKm = Math.min(quiz.bankStart, quiz.bankKm + refill);
          const gainedSkip = quiz.skipsLeft < 3 ? 1 : 0;
          quiz.skipsLeft = Math.min(3, quiz.skipsLeft + gainedSkip);
          checkpoint = { round: survivedNow, refill: gainedKm || refill, gainedSkip };
        }
      }
      if (exact || points >= 80) quiz.difficulty = Math.min(1, quiz.difficulty + 0.14);
      else if (points < 40) quiz.difficulty = Math.max(0, quiz.difficulty - 0.18);
    }
    quiz.streak = points >= 70 ? (quiz.streak || 0) + 1 : 0;
    quiz.bestStreak = Math.max(quiz.bestStreak || 0, quiz.streak);
    const streakBonus = quiz.mode === "classic" && quiz.streak > 0 && quiz.streak % 3 === 0 ? 10 : 0;
    quiz.answers.push({ question, from, to, km, exact, points, streakBonus, safe, deltaKm, capped, bust, checkpoint, hints: quiz.hintLevel || 0, clicked: clicked && clicked !== feature ? fullName(clicked.properties) : "" });
    quiz.points += points + streakBonus;
    if (exact) quiz.exact += 1;
    quiz.answeredAt = performance.now();
    quiz.phase = "reveal";
    closeQuizLightbox();
    drawQuizAnswer();
    const last = quiz.answers.at(-1);
    frameQuizReveal(last);
    renderQuiz();
    const tier = last.bust ? "miss" : last.exact || last.points >= 90 ? "gold" : last.safe || last.points >= 60 ? "good" : last.points >= 25 ? "ok" : "miss";
    playQuizTone(last.checkpoint ? "fanfare" : tier);
    clearQuizFeedbackBorder();
    void quizPanel.offsetWidth;
    quizPanel.classList.add("quiz-fb", `quiz-fb-${tier}`);
    if (state.quizAutoNext) {
      quizRevealTimer = setTimeout(() => {
        if (quiz?.phase === "reveal") nextQuestion();
      }, last.checkpoint ? QUIZ_REVEAL_MS + 700 : QUIZ_REVEAL_MS);
    } else {
      quizPanel.classList.add("quiz-fb-static");
    }
  }

  function labelPointOf(feature) {
    const label = computeRegionLabelGeoJson({ features: [feature] }).features[0];
    return label.geometry.coordinates;
  }

  function addQuizMarker(className, at, text, anchor) {
    const element = document.createElement("div");
    element.className = className;
    element.textContent = text;
    quizMarkers.push(new maplibregl.Marker({ element, anchor }).setLngLat(at).addTo(ctx.getMap()));
  }

  // For each answer so far: the right place, the pin that was dropped, and a line between them.
  // Earlier ones stay on the map, fainter than the latest, unless they are switched off.
  function drawQuizAnswer() {
    quizMarkers.forEach((marker) => marker.remove());
    quizMarkers = [];
    const shapes = [];
    (quizRunning() ? quiz.answers || [] : []).forEach(({ question, from, to, exact }, i) => {
      const { feature, city, name } = question;
      const past = i < quiz.answers.length - 1;
      if (past && !state.quizKeepsAnswers) return;
      const faded = past ? " is-past" : "";
      const properties = { past };
      if (feature) shapes.push({ type: "Feature", properties, geometry: feature.geometry });
      if (!exact) {
        // The short way round, also across the Pacific
        const lng = to[0] - 360 * Math.round((to[0] - from[0]) / 360);
        shapes.push({ type: "Feature", properties, geometry: { type: "LineString", coordinates: [from, [lng, to[1]]] } });
      }
      if (city) {
        addQuizMarker("quiz-city" + faded, city, "", "center");
        addQuizMarker("quiz-name" + faded, city, name, "top");
      } else {
        // Above the area when it is too small to hold the name
        const [west, south, east, north] = mainBox(feature);
        const [a, b] = [ctx.getMap().project([west, north]), ctx.getMap().project([east, south])];
        const fits = b.x - a.x > 25 + (past ? 6 : 8) * name.length && b.y - a.y > (past ? 32 : 45);
        if (fits) addQuizMarker("quiz-name" + faded, labelPointOf(feature), name, "center");
        else addQuizMarker("quiz-name" + faded, [(west + east) / 2, north], name, "bottom");
      }
      addQuizMarker("quiz-pin" + faded, from, "📍", "bottom");
    });
    if (ctx.getMap() && state.styleReady) setSourceData("quiz-answer", { type: "FeatureCollection", features: shapes });
  }

  // Hides every name on the map, which would give the answers away, or brings them back
  function applyQuizToMap() {
    if (!ctx.getMap() || !state.styleReady) return;
    if (quizRunning()) {
      ctx.getMap().getStyle().layers.forEach(({ id, type, layout }) => {
        if (type !== "symbol" || id.startsWith("atlas-") || layout?.visibility === "none") return;
        ctx.getMap().setLayoutProperty(id, "visibility", "none");
        quizHiddenLayers.push(id);
      });
      if (!ctx.getMap().getSource("quiz-answer")) {
        // Unlike the borders, which are gold, or red on the light map
        const onLight = isLightBasemap();
        const byAge = (past, latest) => ["case", ["get", "past"], past, latest];
        ctx.getMap().addSource("quiz-answer", { type: "geojson", data: NO_FEATURES });
        const areas = ["==", ["geometry-type"], "Polygon"];
        const line = ["==", ["geometry-type"], "LineString"];
        ctx.getMap().addLayer({ id: "quiz-area", type: "fill", source: "quiz-answer", filter: areas, paint: { "fill-color": "#22c55e", "fill-opacity": byAge(0.2, 0.42) } });
        ctx.getMap().addLayer({ id: "quiz-outline", type: "line", source: "quiz-answer", filter: areas, paint: { "line-color": "#22c55e", "line-width": byAge(1.2, 2), "line-opacity": byAge(0.7, 1) } });
        ctx.getMap().addLayer({ id: "quiz-line-edge", type: "line", source: "quiz-answer", filter: line, paint: { "line-color": onLight ? "#ffffff" : "#04121f", "line-width": byAge(3.5, 6), "line-opacity": byAge(0.45, 0.85) } });
        ctx.getMap().addLayer({ id: "quiz-line", type: "line", source: "quiz-answer", filter: line, paint: { "line-color": onLight ? "#6d28d9" : "#22d3ee", "line-width": byAge(1.6, 3), "line-opacity": byAge(0.65, 1), "line-dasharray": [2, 1.5] } });
      }
    } else {
      quizHiddenLayers.forEach((id) => ctx.getMap().getLayer(id) && ctx.getMap().setLayoutProperty(id, "visibility", "visible"));
      quizHiddenLayers = [];
    }
    updateBordersAndOverlays();
    drawQuizAnswer();
  }

  function stopQuiz() {
    closeQuizLightbox();
    clearQuizFeedbackBorder();
    const running = quizRunning();
    const was3D = quiz?.was3D;
    quiz = null;
    renderQuiz();
    if (!running) return;
    state.is3D = was3D;
    update3DButton();
    appShell.classList.remove("quiz-on");
    applySidebar();
    applyQuizToMap();
    savePrefs();
    if (!ctx.getMap()) return;
    ctx.getMap().resize();
    if (spinsGlobe() && state.region) {
      const cam = regionCamera(state.region);
      ctx.setOwnCamera(cam);
      ctx.getMap().easeTo({ ...cam, bearing: 0, duration: 600 });
    } else if (was3D) ctx.getMap().easeTo({ pitch: 50, duration: 600 });
    if (state.region) renderAll();
  }

  function distanceText(km) {
    return km < 1 ? "less than 1 km" : `${km < 10 ? km.toFixed(1) : Math.round(km).toLocaleString("en")} km`;
  }

  function resultText() {
    const { question, exact, km, clicked } = quiz.answers.at(-1);
    const { city, name, country, where } = question;
    if (quiz.places) return `${exact ? "Spot on!" : `${km < 1 ? `${Math.max(10, Math.round(km * 100) * 10)} m` : distanceText(km)} away.`}${where ? ` ${where}.` : ""}`;
    if (city) return `${exact ? "Spot on!" : `${distanceText(km)} away.`} ${name === country ? "" : `${name} is the capital of ${country}.`}`;
    return exact ? "Correct!" : `${distanceText(km)} away.${clicked ? ` You clicked ${clicked}.` : ""}`;
  }

  function renderQuiz() {
    quizPanel.classList.toggle("hidden", !quiz);
    quizBtn.classList.toggle("is-active", Boolean(quiz));
    if (!quiz) return;
    const { phase } = quiz;
    const isEndless = quiz.mode === "endless";
    const isDaily = quiz.mode === "daily";
    const button = (action, text, main = true) => `<button type="button" class="action-btn${main ? " is-active" : ""}" data-quiz="${action}">${text}</button>`;
    const keep = `<div class="quiz-opts">
      <label class="quiz-keep"><input type="checkbox"${state.quizKeepsAnswers ? " checked" : ""} /> Keep guesses</label>
      <label class="quiz-auto"><input type="checkbox"${state.quizAutoNext ? " checked" : ""} /> Auto-next</label>
      <label class="quiz-sound"><input type="checkbox"${state.quizSound ? " checked" : ""} /> Sound</label>
    </div>`;
    const last = quiz.answers?.at(-1);
    let answer = "";
    if (isEndless && quiz.skippedNote) {
      answer = `<div class="quiz-last"><span><strong>${escapeHtml(quiz.skippedNote)}</strong></span></div>`;
    } else if (last) {
      const badge = isEndless
        ? last.safe
          ? `<b class="quiz-delta-safe">${last.deltaKm > 0 ? `+${last.deltaKm.toLocaleString("en")} km bonus` : "Safe! 0 km"}</b>`
          : `<b class="quiz-delta-loss">-${Math.abs(last.deltaKm).toLocaleString("en")} km${last.capped ? " (capped)" : ""}</b>`
        : `<b class="quiz-points">+${last.points}${last.streakBonus ? ` (+${last.streakBonus})` : ""}</b>`;
      answer = `<div class="quiz-last"><span><strong>${escapeHtml(last.question.name)}</strong> ${badge}</span><span>${escapeHtml(resultText())}</span></div>`;
    }
    let html = "";
    if (phase === "setup") {
      const modeTabs = `<div class="quiz-mode-toggle" role="group" aria-label="Quiz mode">
        <button type="button" class="quiz-mode-btn${isDaily ? " is-active" : ""}" data-quiz-mode="daily">Daily · 5</button>
        <button type="button" class="quiz-mode-btn${quiz.mode === "classic" ? " is-active" : ""}" data-quiz-mode="classic">10 Rounds</button>
        <button type="button" class="quiz-mode-btn${isEndless ? " is-active" : ""}" data-quiz-mode="endless">Endless · km</button>
      </div>`;
      if (isDaily) {
        const daily = readDailyState();
        const today = localDateIso(0);
        const done = daily.results?.[today];
        const dStreak = dailyStreakNow(daily);
        const dayLabel = new Date().toLocaleDateString("en-GB", { day: "numeric", month: "long" });
        html = `<strong>Daily Photo Challenge</strong>
          ${modeTabs}
          <div class="quiz-daily-card">
            <div class="quiz-daily-head"><strong>${escapeHtml(dayLabel)} · 5 world landmarks</strong>${dStreak ? `<span class="quiz-streak">🔥 ${dStreak}-day streak</span>` : ""}</div>
            ${
              done
                ? `<span class="quiz-best-note">Completed today: <b>${escapeHtml(done.points)} / ${escapeHtml(Number(done.total) * 100)}</b> (${escapeHtml(done.exact)}/${escapeHtml(done.total)} exact) · ${escapeHtml(done.emojis)}</span>
                   <div class="quiz-row">${button("start", "Replay for practice", false)}${button("copy-daily", "Copy today's score")}</div>`
                : `<span class="quiz-best-note">Everyone gets the same 5 iconic photos today. Click any photo to enlarge.</span>
                   <div class="quiz-row">${button("start", "Play today's 5")}</div>`
            }
          </div>`;
      } else {
        const savedScore = readQuizScores()[quizScoreKey(quiz.set, quiz.mode)];
        const bestLine = savedScore
          ? isEndless
            ? `<span class="quiz-best-note">Personal best: <b>${escapeHtml(savedScore.best)} ${savedScore.best === 1 ? "round" : "rounds"}</b> · ${escapeHtml(savedScore.plays)} ${savedScore.plays === 1 ? "play" : "plays"}</span>`
            : `<span class="quiz-best-note">Personal best: <b>${escapeHtml(Number(savedScore.best).toLocaleString("en"))}</b> / 1,000 · ${escapeHtml(savedScore.plays)} ${savedScore.plays === 1 ? "play" : "plays"}</span>`
          : isEndless
          ? `<span class="quiz-best-note">10,000 km bank on World (max 4,500 km loss/miss). Refill +1,500 km & +1 Skip every 5 rounds.</span>`
          : "";
        html = `<strong>What do you want to be tested on?</strong>
          ${modeTabs}
          <div class="quiz-row"><select id="quizSet" class="county-select" aria-label="Quiz subject">${quizSetOptions()}</select>${button("start", "Start")}</div>
          ${bestLine}
          ${quiz.note ? `<span role="status">${escapeHtml(quiz.note)}</span>` : ""}`;
      }
    } else if (phase === "loading") {
      html = "<strong>Loading…</strong>";
    } else if (phase === "reveal" && last) {
      const tier = last.bust ? "is-miss" : last.exact || last.points >= 90 ? "is-gold" : last.safe || last.points >= 60 ? "is-good" : last.points >= 25 ? "is-ok" : "is-miss";
      const badgeText = isEndless
        ? last.safe
          ? last.deltaKm > 0
            ? `+${last.deltaKm.toLocaleString("en")} km bonus`
            : "Safe! 0 km"
          : `-${Math.abs(last.deltaKm).toLocaleString("en")} km${last.capped ? " (max)" : ""}`
        : `+${last.points}${last.streakBonus ? ` (+${last.streakBonus})` : ""} pts`;
      const isFinal = isEndless ? quiz.bankKm <= 0 : quiz.at + 1 >= quiz.questions.length;
      const topBar = isEndless
        ? (() => {
            const pct = Math.max(0, Math.min(100, (quiz.bankKm / quiz.bankStart) * 100));
            const fillCls = pct <= 20 ? " is-low" : pct <= 45 ? " is-warn" : "";
            return `<div class="quiz-bank-wrap">
              <div class="quiz-bank-head">
                <span>Round ${quiz.at + 1} · <span class="quiz-diff-pill">${difficultyLabel(quiz.difficulty)}</span></span>
                <span><b>${Math.round(quiz.bankKm).toLocaleString("en")}</b> / ${quiz.bankStart.toLocaleString("en")} km</span>
              </div>
              <div class="quiz-bank-bar"><span class="quiz-bank-fill${fillCls}" style="width:${pct.toFixed(1)}%"></span></div>
            </div>`;
          })()
        : quizPipsHtml(quiz.answers, quiz.questions.length, -1);
      const streakTag = quiz.streak >= 2 ? `<span class="quiz-streak">🔥 ${quiz.streak} streak${last.streakBonus ? " +10" : ""}</span>` : "";
      const noteText = [last.question.note, last.question.year && !String(last.question.note || "").includes(last.question.year) ? last.question.year : ""].filter(Boolean).join(" · ");
      const checkpointBanner = last.checkpoint
        ? `<div class="quiz-checkpoint">★ Checkpoint Round ${last.checkpoint.round}! +${last.checkpoint.refill.toLocaleString("en")} km${last.checkpoint.gainedSkip ? " & +1 Skip" : ""}</div>`
        : "";
      html = `${topBar}
        ${checkpointBanner}
        <div class="quiz-reveal-head">
          <strong class="quiz-question">${escapeHtml(last.question.name)}</strong>
          <span class="quiz-reveal-badge ${tier}">${escapeHtml(badgeText)}</span>
        </div>
        <span>${escapeHtml(resultText())}</span>
        ${noteText ? `<span class="quiz-reveal-note">${escapeHtml(noteText)}</span>` : ""}
        <div class="quiz-reveal-foot">
          ${streakTag || `<span class="quiz-progress">${state.quizAutoNext ? (isFinal ? "Finishing up…" : "Next question…") : "Click map or Next to continue"}</span>`}
          ${button("next", isFinal ? "See results →" : "Next →")}
        </div>`;
    } else if (phase === "done") {
      const { points, exact, questions, answers, recorded, bestStreak, dailyRecord } = quiz;
      const avgKm = answers.length ? answers.reduce((s, a) => s + a.km, 0) / answers.length : 0;
      const survived = answers.filter((a) => !a.bust).length;
      const maxPts = questions.length * 100;
      const rank = isEndless ? endlessRank(survived, quiz.cleared) : quizRank(points, maxPts);
      const verdict = quiz.cleared ? `Incredible - you cleared all ${answers.length} landmarks in the pool!` : quizVerdict(quiz);
      const headline = isEndless
        ? `Survived ${survived} ${survived === 1 ? "round" : "rounds"}`
        : `${points.toLocaleString("en")} / ${maxPts.toLocaleString("en")} points`;
      const dailyBadge = isDaily && dailyRecord
        ? `<span class="quiz-new-best">🔥 ${dailyRecord.streak}-day streak${dailyRecord.official ? "" : " (practice)"}</span>`
        : "";
      const boardRows = (recorded?.top || [])
        .map((row, i) =>
          isEndless
            ? `<div class="quiz-board-row${row.id === recorded.runId ? " is-current" : ""}"><span>#${i + 1} · ${row.survived} ${row.survived === 1 ? "round" : "rounds"} <small>(avg ${distanceText(row.avgKm || 0)})</small></span><small>${escapeHtml(row.date)}</small></div>`
            : `<div class="quiz-board-row${row.id === recorded.runId ? " is-current" : ""}"><span>#${i + 1} · ${row.points.toLocaleString("en")} pts <small>(${row.exact}/${row.total} exact)</small></span><small>${escapeHtml(row.date)}</small></div>`
        )
        .join("");
      const roundRows = answers
        .map((a, i) => {
          const right = isEndless ? (a.safe ? "Safe" : `-${Math.abs(a.deltaKm).toLocaleString("en")} km`) : `+${a.points}`;
          return `<button type="button" class="quiz-round-item" data-quiz-fly="${i}"><span>${i + 1}. ${escapeHtml(a.question.name)}<small>${a.exact ? "spot on" : distanceText(a.km)}</small></span><b>${right}</b></button>`;
        })
        .join("");
      html = `<div class="quiz-summary">
        ${isEndless && last ? answer : ""}
        <div class="quiz-rank-row">
          <span class="quiz-rank-pill">${escapeHtml(rank)}</span>
          ${dailyBadge || (recorded?.isNewBest ? '<span class="quiz-new-best">★ New personal best!</span>' : "")}
        </div>
        <strong class="quiz-question">${headline}</strong>
        ${!isEndless ? quizPipsHtml(answers, questions.length, -1) : ""}
        <p class="quiz-verdict">${escapeHtml(verdict)}</p>
        <span class="quiz-stats-line">${exact} spot on · avg ${distanceText(avgKm)}${bestStreak >= 2 ? ` · 🔥 ${bestStreak} best streak` : ""}</span>
        ${boardRows ? `<div class="quiz-board"><div class="quiz-board-title">${isEndless ? "Your longest runs" : "Your top scores"} · ${escapeHtml(quizSetLabel(quiz.set))}</div><div class="quiz-board-list">${boardRows}</div></div>` : ""}
        <details class="quiz-rounds"><summary>${answers.length === 1 ? "Review 1 round" : `Review all ${answers.length} rounds`}</summary><div class="quiz-round-list">${roundRows}</div></details>
        <div class="quiz-row">${button("start", isDaily ? "Replay" : "Play again")}${button("copy", "Copy score", false)}${button("setup", "Change quiz", false)}</div>
      </div>`;
    } else {
      const { at, questions, points, photoOnly, answers, streak, hintLevel } = quiz;
      const q = questions[at];
      const prompt = photoOnly ? "Where was this photo taken?" : `Where is ${escapeHtml(q.name)}?`;
      const streakTag = streak >= 2 ? `<span class="quiz-streak">🔥 ${streak} streak</span>` : "";
      const [quizKind, , quizSlug] = quiz.set.split(":");
      let clue1 = "";
      let clue2 = "";
      let clue2Label = "Country";
      if (photoOnly || quiz.places) {
        clue1 = [q.continent, q.category, q.year].filter(Boolean).join(" · ");
        clue2 = q.where && !clue1.includes(q.where) ? q.where : "";
      } else if (quizKind === "capitals") {
        if (quizSlug === "all-world" && q.continent) clue1 = q.continent;
        if (q.country && q.country !== q.name) {
          if (clue1) clue2 = `Capital of ${q.country}`;
          else clue1 = `Capital of ${q.country}`;
        }
      } else if ((quizKind === "countries" && quizSlug === "all-world") || quizKind === "regions") {
        clue1 = q.continent || "";
      }
      const hint1Cost = Math.max(50, Math.round((quiz.bankStart * 0.03) / 50) * 50);
      const hint2Cost = Math.max(100, Math.round((quiz.bankStart * 0.06) / 50) * 50);
      const shownHint =
        clue1 || clue2
          ? hintLevel >= 2 && clue2
            ? [clue1, clue2].filter(Boolean).join(" · ")
            : hintLevel >= 1
            ? clue1 || clue2
            : ""
          : "";
      const hintBtn =
        clue1 || clue2
          ? hintLevel === 0
            ? `<button type="button" class="quiz-hint-btn" data-quiz="hint">${isEndless ? `Hint (-${hint1Cost} km)` : "Hint (-15%)"}</button>`
            : hintLevel === 1 && clue1 && clue2
            ? `<button type="button" class="quiz-hint-btn" data-quiz="hint">${isEndless ? `${clue2Label} (-${hint2Cost} km)` : `${clue2Label} (-35%)`}</button>`
            : ""
          : "";
      const skipBtn = isEndless && quiz.skipsLeft > 0 ? `<button type="button" class="quiz-hint-btn" data-quiz="skip" title="Skip this landmark without losing km">Skip (${quiz.skipsLeft})</button>` : "";
      const clueRow = shownHint || hintBtn || skipBtn
        ? `<div class="quiz-clue-row"><span class="quiz-hint-text">${escapeHtml(shownHint)}</span><span class="quiz-clue-actions">${hintBtn}${skipBtn}</span></div>`
        : "";
      let topStrip = "";
      if (isEndless) {
        const pct = Math.max(0, Math.min(100, (quiz.bankKm / quiz.bankStart) * 100));
        const fillCls = pct <= 20 ? " is-low" : pct <= 45 ? " is-warn" : "";
        topStrip = `<div class="quiz-bank-wrap">
          <div class="quiz-bank-head">
            <span>Round ${at + 1} · <span class="quiz-diff-pill">${difficultyLabel(quiz.difficulty)}</span></span>
            <span><b>${Math.round(quiz.bankKm).toLocaleString("en")}</b> / ${quiz.bankStart.toLocaleString("en")} km</span>
          </div>
          <div class="quiz-bank-bar" role="progressbar" aria-valuenow="${Math.round(quiz.bankKm)}" aria-valuemax="${quiz.bankStart}"><span class="quiz-bank-fill${fillCls}" style="width:${pct.toFixed(1)}%"></span></div>
        </div>
        ${streakTag ? `<div class="quiz-meta-row"><span class="quiz-progress">Within ${quiz.safeKm} km = safe</span>${streakTag}</div>` : `<div class="quiz-meta-row"><span class="quiz-progress">Within ${quiz.safeKm} km = safe · Bullseye = +${Math.round(quiz.bankStart * 0.025)} km</span></div>`}`;
      } else {
        topStrip = `${quizPipsHtml(answers, questions.length, at)}<div class="quiz-meta-row"><span class="quiz-progress">Question ${at + 1} of ${questions.length} · ${points.toLocaleString("en")} pts</span>${streakTag}</div>`;
      }
      html = `${topStrip}<strong class="quiz-question">${prompt}</strong>${clueRow}`;
      if (q.photo) {
        const src = photoOnly ? hiResPhoto(q.photo) : q.photo;
        const zoomTag = photoOnly ? '<span class="quiz-zoom-tag">Click to enlarge</span>' : "";
        html = `<div class="quiz-place${photoOnly ? " is-photo-only" : ""}">
          <button type="button" class="quiz-photo-btn" data-quiz="zoom" data-src="${escapeHtml(src)}" data-fallback="${escapeHtml(q.photo)}" title="Click to enlarge photo">
            <img src="${escapeHtml(src)}" data-fallback="${escapeHtml(q.photo)}" alt="" />${zoomTag}
          </button>
          <div>${html}</div>
        </div>`;
      }
      html = answer + html + (last || quiz.skippedNote ? "" : "<span>Click where you think it is. Drag to move the map.</span>");
    }
    quizPanel.innerHTML = `<div aria-live="polite">${html}</div>${phase === "setup" || phase === "loading" ? "" : keep}<button type="button" class="quiz-close" data-quiz="stop" title="End the quiz (Esc)" aria-label="End the quiz">×</button>`;
    if (phase === "setup" && document.getElementById("quizSet")) document.getElementById("quizSet").value = quiz.set;
    const quizImg = quizPanel.querySelector(".quiz-place img");
    quizImg?.addEventListener("error", () => {
      const fb = quizImg.dataset.fallback;
      if (fb && quizImg.src !== fb) quizImg.src = fb;
      else quizImg.closest(".quiz-photo-btn")?.remove();
    });
    if (phase !== "ask") quizPanel.querySelector(".action-btn")?.focus({ preventScroll: true }); // so that Enter goes on
  }

  quizBtn.addEventListener("click", () => (quiz ? stopQuiz() : openQuizSetup()));
  quizPanel.addEventListener("click", async (e) => {
    const modeBtn = e.target.closest("[data-quiz-mode]");
    if (modeBtn && quiz?.phase === "setup") {
      quiz.mode = preferredQuizMode = modeBtn.dataset.quizMode;
      quiz.note = "";
      renderQuiz();
      return;
    }
    const fly = e.target.closest("[data-quiz-fly]");
    if (fly && quiz?.answers) {
      const a = quiz.answers[Number(fly.dataset.quizFly)];
      if (a) {
        clearTimeout(quizAreaTimer);
        const pt = a.to || a.question.city || (a.question.feature && labelPointOf(a.question.feature));
        if (pt) ctx.getMap()?.easeTo({ center: pt, zoom: Math.max(ctx.getMap().getZoom(), a.question.city ? 5.5 : 4.2), duration: 600 });
      }
      return;
    }
    const btn = e.target.closest("[data-quiz]");
    const action = btn?.dataset.quiz;
    if (action === "start") startQuiz(document.getElementById("quizSet")?.value || quiz.set, quiz?.mode || preferredQuizMode);
    if (action === "next" && quiz?.phase === "reveal") nextQuestion();
    if (action === "setup") openQuizSetup();
    if (action === "stop") stopQuiz();
    if (action === "zoom") openQuizLightbox(btn.dataset.src, btn.dataset.fallback);
    if (action === "skip") skipQuizQuestion();
    if (action === "hint" && quiz?.phase === "ask") {
      const nextLevel = (quiz.hintLevel || 0) + 1;
      if (quiz.mode === "endless") {
        const cost = nextLevel === 1 ? Math.max(50, Math.round((quiz.bankStart * 0.03) / 50) * 50) : Math.max(100, Math.round((quiz.bankStart * 0.06) / 50) * 50);
        quiz.bankKm = Math.max(1, quiz.bankKm - cost);
      }
      quiz.hintLevel = nextLevel;
      renderQuiz();
    }
    if (action === "copy-daily") {
      const daily = readDailyState();
      const done = daily.results?.[localDateIso(0)];
      if (done) {
        const dayLabel = new Date().toLocaleDateString("en-GB", { day: "numeric", month: "short" });
        const dStreak = dailyStreakNow(daily);
        const nums = Array.isArray(done.scores) ? `\n[${done.scores.join(", ")}]` : "";
        const text = `Picture Atlas Daily · ${dayLabel}\n${done.points}/${done.total * 100} (${quizRank(done.points, done.total * 100)})${dStreak >= 2 ? ` · 🔥${dStreak}` : ""}\n${done.emojis}${nums}\nhttps://pictureatlas.org/quiz`;
        try {
          await navigator.clipboard.writeText(text);
          btn.textContent = "Copied ✓";
          setTimeout(() => { if (btn.isConnected) btn.textContent = "Copy today's score"; }, 2000);
        } catch (_) {
          window.prompt("Copy your daily score:", text);
        }
      }
    }
    if (action === "copy" && quiz?.phase === "done") {
      const text = quizShareText(quiz);
      try {
        await navigator.clipboard.writeText(text);
        btn.textContent = "Copied ✓";
        setTimeout(() => { if (btn.isConnected) btn.textContent = "Copy score"; }, 2000);
      } catch (_) {
        window.prompt("Copy your quiz score:", text);
      }
    }
  });
  ["mousedown", "wheel", "touchstart"].forEach((evt) => {
    document.getElementById("map").addEventListener(evt, () => clearTimeout(quizAreaTimer), { passive: true, capture: true }); // the visitor moves the map
  });
  quizPanel.addEventListener("change", (e) => {
    if (e.target.id === "quizSet" && quiz?.phase === "setup") {
      quiz.set = e.target.value;
      quiz.note = "";
      renderQuiz();
      return;
    }
    if (e.target.closest(".quiz-sound")) {
      state.quizSound = e.target.checked;
      savePrefs();
      if (state.quizSound) playQuizTone("good");
      quizPanel.querySelector(".action-btn")?.focus({ preventScroll: true });
      return;
    }
    if (e.target.closest(".quiz-auto")) {
      state.quizAutoNext = e.target.checked;
      savePrefs();
      if (quiz?.phase === "reveal") {
        clearTimeout(quizRevealTimer);
        quizRevealTimer = null;
        quizPanel.classList.toggle("quiz-fb-static", !state.quizAutoNext);
        if (state.quizAutoNext) {
          quizRevealTimer = setTimeout(() => {
            if (quiz?.phase === "reveal") nextQuestion();
          }, QUIZ_REVEAL_MS);
        }
      }
      quizPanel.querySelector(".action-btn")?.focus({ preventScroll: true });
      return;
    }
    if (!e.target.closest(".quiz-keep")) return;
    state.quizKeepsAnswers = e.target.checked;
    savePrefs();
    drawQuizAnswer();
    quizPanel.querySelector(".action-btn")?.focus({ preventScroll: true }); // so that Enter still goes on
  });


    return {
      PLACE_QUIZZES,
      current: () => quiz,
      isRunning: quizRunning,
      openSetup: openQuizSetup,
      start: startQuiz,
      stop: stopQuiz,
      applyToMap: applyQuizToMap,
      forgetHiddenLayers: () => {
        quizHiddenLayers = [];
      },
      drawAnswer: drawQuizAnswer,
      answer: answerQuestion,
      setOptions: quizSetOptions,
      closeLightbox: closeQuizLightbox,
      isLightboxOpen: () => Boolean(quizLightbox && !quizLightbox.classList.contains("hidden")),
    };
  };
})();
