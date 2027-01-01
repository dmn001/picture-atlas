/* Play History controller: chronological landmark playback, globe/frame photo timeline, and scrubbing. */
(() => {
  globalThis.createHistoryController = function createHistoryController(ctx) {
    const {
      COLORS,
      FUTURE_STATUS,
      PNG_PHOTOS_URL,
      SVG,
      appShell,
      detailCard,
      closeDetailBtn,
      state,
      storedPhotos,
      escapeHtml,
      formatYear,
      posToYear,
      yearToPos,
      fetchJson,
      readExtras,
      loadShortList,
      goTo,
      markerColor,
      boxesOverlap,
      drawFrameLine,
      isBehindGlobe,
      nearestCopy,
      onMap,
      regionCamera,
      chosenAreaCard,
      smallCountryCards,
      selectLandmark,
      applySidebar,
      setOptionsOpen,
      setOrbiting,
      closeFavorites,
      currentQuiz,
      stopQuiz,
      stopSpeaking,
      stopTour,
      syncAnthem,
      renderAll,
      updateAddress,
      updateBordersAndOverlays,
    } = ctx;
    const { kmBetween } = QuizLogic;


  /* ---------------- PLAY HISTORY ---------------- */

  // The places of the region appear in the order in which they were built. Only those with a known year: natural
  // places and the ones that are just "historic" have a stand-in year.
  const HISTORY_MS = 34000; // at least
  const HISTORY_PHOTO_MS = 1150; // for each photo around the map, so that a wide screen with more of them takes longer
  const HISTORY_STEPS = 48; // groups of places that light up together, each a layer: changing one number of a layer is cheap
  const HISTORY_FACES = 18; // best-known places that are shown with their photo
  const HISTORY_HIDDEN = ["atlas-favorites", "atlas-gpu-points", "atlas-gpu-labels", "vegas-strip-core"];
  const HISTORY_NEAR_KM = 7200;
  const GRIM = /camp\b|massacre|genocide|holocaust|prison|execution|extermination/i;
  const historyShow = document.getElementById("historyShow");
  const historyPlace = document.getElementById("historyPlace");
  const historyPauseBtn = document.getElementById("historyPauseBtn");
  const historyTrack = document.getElementById("historyTrack");
  let historyRun = null; // the running show

  const historyLines = document.getElementById("historyLines");
  const HISTORY_LINE_MS = 2500; // a new photo keeps its line at least so long, also when the next one comes right after it
  const HISTORY_LEAD = 0.02; // the show starts this much of the timeline before the first place
  const HISTORY_PHOTOS = 50; // at most, around the edge of the map: as many as fit, some 25 on a laptop

  const historyLayer = (i) => `history-${i}`;

  // Where the globe is turned to: over all the time from the first to the last year
  const historyCenter = (at) => [70 - 160 * at, 26 + 8 * Math.sin(Math.PI * at)];

  // The lesser places with a year, of one country or region: all of them at once, not by area as on the map. With them
  // the ring is full in most countries. A continent and the world have enough without
  const datedExtras = new Map(); // "atlas/region" -> places
  const DATED_WAIT_MS = 5000;

  async function loadDatedExtras() {
    const { atlas, meta, region } = state;
    const key = `${atlas}/${region.slug}`;
    if (atlas === "vegas" || region.slug === "all-world" || region.slug.startsWith("group-") || datedExtras.has(key)) return;
    try {
      const url = `/api/atlas/${encodeURIComponent(atlas)}/dated/${encodeURIComponent(region.slug)}?v=9`;
      const file = await Promise.race([fetchJson(url), new Promise((_, stop) => setTimeout(stop, DATED_WAIT_MS, new Error("Too slow")))]);
      datedExtras.set(key, readExtras(file, atlas, meta));
    } catch (e) {
      console.warn("Lesser places not loaded:", e); // the show has the best-known ones, and asks again next time
    }
  }

  /* Where something is being built, the last part of the timeline is the future: up to the year when the last of it should
     be ready. The past then has the same timeline as always, only that much shorter */
  const HISTORY_TODAY = 875; // of 1000. With 48 steps that leaves 6 whole ones
  const HISTORY_AHEAD = 4; // years at least, so that a single place of next year does not take all of that part
  let historyToday = 1000; // where today is in this show
  let historyEnd = 0; // its last year

  const isToCome = (item) => item.status === "building" && /\d/.test(item.yearDisplay);
  const thisYear = () => posToYear(1000);

  function historyPos(item) {
    if (!isToCome(item)) return Math.min((yearToPos(item.built) / 1000) * historyToday, historyToday < 1000 ? historyToday - 0.1 : 1000); // before today
    const ahead = (item.built - thisYear()) / (historyEnd - thisYear());
    return historyToday + Math.min(1, ahead) * (1000 - historyToday);
  }

  function historyYearAt(pos) {
    if (pos <= historyToday) return posToYear((pos / historyToday) * 1000);
    return Math.floor(thisYear() + ((pos - historyToday) / (1000 - historyToday)) * (historyEnd - thisYear()));
  }

  function historyPlaces(future) {
    const { region } = state;
    const isHere = (item) => (region.isOverview ? !region.groupFilter || item.groupName === region.groupFilter : item.regionSlug === region.slug);
    const items = (region?.landmarks || [])
      .concat(datedExtras.get(`${state.atlas}/${region?.slug}`) || [], future.filter(isHere))
      .filter((item) => item.category !== "natural" && (!FUTURE_STATUS[item.status] || isToCome(item)) && /\d/.test(item.yearDisplay) && !(ctx.isRoundMap() && item.lat > PolarMap.EDGE));
    const years = items.filter(isToCome).map((item) => item.built);
    historyToday = years.length ? HISTORY_TODAY : 1000;
    historyEnd = Math.max(thisYear() + HISTORY_AHEAD, ...years);
    return items.map((item) => ({ item, pos: historyPos(item) })).sort((a, b) => a.pos - b.pos);
  }

  const historyStep = (pos) => Math.min(HISTORY_STEPS - 1, Math.floor((pos / 1000) * HISTORY_STEPS));
  const isAhead = (step) => historyToday < 1000 && step >= historyStep(historyToday);

  // How many places come from each stretch of the timeline. It is the timeline of the slider, where recent
  // centuries get more room than ancient ones
  function drawHistoryChart(places) {
    const counts = Array(HISTORY_STEPS).fill(0);
    places.forEach(({ pos }) => (counts[historyStep(pos)] += 1));
    const most = Math.max(...counts, 1);
    const bars = counts
      .map((count, i) => {
        const height = count && Math.max(3, (count / most) * 100); // even one place can be seen
        return `<rect ${isAhead(i) ? 'class="ahead" ' : ""}x="${i + 0.1}" y="${100 - height}" width="0.8" height="${height}" />`;
      })
      .join("");
    for (const id of ["historyChart", "historyBar"]) {
      const svg = document.getElementById(id);
      svg.setAttribute("viewBox", `0 0 ${HISTORY_STEPS} 100`);
      svg.innerHTML = bars;
    }
    const marks = [0, 250, 500, 750, 1000].map((pos) => (pos / 1000) * historyToday);
    if (historyToday < 1000) marks.push(1000);
    document.getElementById("historyScale").innerHTML = marks
      .map((pos) => `<span ${pos > historyToday ? 'class="ahead" ' : ""}style="left:${pos / 10}%">${escapeHtml(formatYear(historyYearAt(pos)))}</span>`)
      .join("");
  }

  // The country or region on screen, in Mercator coordinates: its mainland, the islands near it, and other parts with many
  // of its landmarks. So with Hokkaido, but without Alaska and Svalbard. Null for the world and groups of countries
  const NEAR_MAINLAND = 0.15; // as a share of the size of what is already in
  const MANY_LANDMARKS = 0.15; // of all

  function outlineBox(own, landmarks) {
    const { atlas, region, meta } = state;
    const all = state.bordersByAtlas.get(atlas)?.features || [];
    const features = atlas !== "world" && region.slug === meta.allSlug ? all : all.filter((f) => f.properties.slug === region.slug);
    const center = maplibregl.MercatorCoordinate.fromLngLat(own.center);
    const parts = features
      .flatMap(({ geometry }) => (geometry.type === "Polygon" ? [geometry.coordinates] : geometry.coordinates))
      .map(([outer]) => {
        const xs = [], ys = [];
        let twiceArea = 0;
        outer.forEach((at, i) => {
          const { x, y } = maplibregl.MercatorCoordinate.fromLngLat(at);
          xs.push(x);
          ys.push(y);
          if (i) twiceArea += xs[i - 1] * y - x * ys[i - 1];
        });
        const bounds = (values) => values.reduce(([low, high], value) => [Math.min(low, value), Math.max(high, value)], [Infinity, -Infinity]);
        const [x, y] = [bounds(xs), bounds(ys)];
        const turn = Math.round(center.x - (x[0] + x[1]) / 2); // the copy of the world that is in view
        return { x: x.map((value) => value + turn), y, area: Math.abs(twiceArea) };
      });
    if (!parts.length) return null;
    const main = parts.reduce((a, b) => (b.area > a.area ? b : a));
    const holds = ({ x, y }, spot) => spot.x >= x[0] && spot.x <= x[1] && spot.y >= y[0] && spot.y <= y[1];
    const box = { x: [...main.x], y: [...main.y] };
    const add = (part) => ["x", "y"].forEach((axis) => (box[axis] = [Math.min(box[axis][0], part[axis][0]), Math.max(box[axis][1], part[axis][1])]));
    const isNear = (part) => {
      const gap = (axis) => Math.max(0, part[axis][0] - box[axis][1], box[axis][0] - part[axis][1]);
      return Math.hypot(gap("x"), gap("y")) < NEAR_MAINLAND * Math.max(box.x[1] - box.x[0], box.y[1] - box.y[0]);
    };
    let others = parts.filter((part) => part !== main && part.area > main.area / 100);
    others.filter((part) => landmarks.filter((spot) => holds(part, spot)).length > landmarks.length * MANY_LANDMARKS).forEach(add);
    // From island to island, as in Indonesia
    for (let found = others; found.length; ) {
      found = others.filter(isNear);
      found.forEach(add);
      others = others.filter((part) => !found.includes(part));
    }
    return box;
  }

  // A country that would have to shrink by more than this many levels leaves out what is empty, like the far north of
  // Canada: where its landmarks take up less than this share of its height or width, only their part is shown, and this much around it
  const HISTORY_SHRINK = 0.7;
  const HISTORY_EMPTY = 0.55;
  const HISTORY_AROUND = 0.25;

  // Room around the edge for the photos. In what is left the whole country, or, where that would be too small, the part
  // of it with the places
  function historyFrameCamera(places, foot) {
    const { width, height } = PhotoLayout.tileFor(ctx.getMap().getContainer().clientWidth);
    const padding = { top: height + 34, right: width + 34, bottom: foot + 14, left: width + 34 };
    const free = { x: ctx.getMap().getContainer().clientWidth - padding.left - padding.right, y: ctx.getMap().getContainer().clientHeight - padding.top - padding.bottom };
    const own = regionCamera(state.region);
    const world = state.region.slug === "all-world";
    const spotOf = (item) => maplibregl.MercatorCoordinate.fromLngLat(nearestCopy(onMap(item), own.center[0]));
    const spots = places
      .filter(({ item }) => !world || (item.lat > -48 && item.lat < 68)) // the far north and south would make the rest small
      .map(({ item }) => spotOf(item));
    const fit = (cut, among = spots) => {
      const range = (axis) => {
        const values = among.map((spot) => spot[axis]).sort((a, b) => a - b);
        const left = Math.ceil(values.length * cut);
        return [values[left], values.at(-1 - left)];
      };
      const [x, y] = [range("x"), range("y")];
      return { x, y, zoom: zoomFor({ x, y }) };
    };
    const zoomFor = ({ x, y }) => Math.log2(Math.min(free.x / (x[1] - x[0]), free.y / (y[1] - y[0])) / 512);
    const middle = ([low, high]) => (low + high) / 2;
    const at = (x, y) => Object.values(new maplibregl.MercatorCoordinate(x, y).toLngLat());
    // Few places say little about the size of a country, and some islands far away should not make the rest tiny
    const fits = spots.length < 4 ? [] : [0, 0.04].map((cut) => fit(cut));
    const best = world || state.atlas === "vegas" ? fits[0] : fits.find(({ zoom }) => zoom > own.zoom - 1.2) || null;
    // All landmarks, also those without a year, but a few far away do not count
    const listed = (state.region.landmarks || []).map(spotOf);
    const most = listed.length < 4 ? null : fit(0.04, listed);
    const outline = world || state.atlas === "vegas" ? null : outlineBox(own, listed);
    if (!outline) return best ? { center: at(middle(best.x), middle(best.y)), zoom: Math.min(best.zoom, own.zoom + 1.2), padding } : { center: own.center, zoom: own.zoom - 0.6, padding };

    // In the middle of the free part, as large as in the normal view or else as large as fits
    const country = state.atlas === "world" || state.region.slug === state.meta.allSlug; // a state or province always shows whole
    const shrinks = zoomFor(outline) < own.zoom - HISTORY_SHRINK;
    const shown = (axis) => {
      const [low, high] = outline[axis];
      if (!most || !shrinks || !country) return [low, high];
      const [from, to] = most[axis];
      const around = (to - from) * HISTORY_AROUND;
      return to - from < (high - low) * HISTORY_EMPTY ? [Math.max(low, from - around), Math.min(high, to + around)] : [low, high];
    };
    const view = { x: shown("x"), y: shown("y") };
    return { center: at(middle(view.x), middle(view.y)), zoom: Math.min(own.zoom, zoomFor(view)), padding };
  }

  // Many PNG files are maps, plans or logos. png-photos.json has those that are photos, looked at one by one
  let pngPhotos = null;

  async function loadPngPhotos() {
    if (pngPhotos) return;
    try {
      pngPhotos = new Set((await fetchJson(PNG_PHOTOS_URL)).map((short) => PhotoAddress.expand(short)));
    } catch (e) {
      console.warn("List of PNG photos not loaded:", e); // the show goes on without them, and asks again next time
    }
  }

  function canShowInHistory({ item }) {
    const photo = storedPhotos.get(item.id) || "";
    return (/\.jpe?g/i.test(photo) || Boolean(pngPhotos?.has(photo))) && !GRIM.test(`${item.name} ${item.condition}`);
  }

  // The panel and the cards stay inside the photos
  function sizeHistoryRing() {
    const { width, height } = PhotoLayout.tileFor(ctx.getMap().getContainer().clientWidth - 24);
    appShell.style.setProperty("--ring-w", `${width + 24}px`);
    appShell.style.setProperty("--ring-h", `${height + 24}px`);
  }

  // The photos that will be around the map at the end, in the order of time, like the hours of a clock. All get their
  // spot now, so that none has to move, and each appears when its year comes. They are the best-known places of every
  // stretch of the timeline, and where that leaves room, the lesser places of the country from the best known down
  function frameHistory(show) {
    sizeHistoryRing();
    const map = ctx.getMap().getContainer().getBoundingClientRect();
    const boxOf = (el) => {
      const rect = el?.getBoundingClientRect();
      return rect?.width ? { x1: rect.left - map.left, x2: rect.right - map.left, y1: rect.top - map.top, y2: rect.bottom - map.top } : null;
    };
    const corner = boxOf(document.querySelector(".system-corner"));
    const area = { x1: 12, x2: map.width - 12, y1: corner ? 28 : 12, y2: map.height - 12 }; // below the clock
    const panel = boxOf(historyShow.querySelector(".history-foot"));
    const taken = [panel, corner, boxOf(document.querySelector(".maplibregl-ctrl-bottom-right .maplibregl-ctrl-attrib"))].filter(Boolean);
    const most = PhotoLayout.clock({ area, taken, max: HISTORY_PHOTOS }).length;
    const { width, height } = PhotoLayout.tileFor(area.x2 - area.x1);
    const stretches = Array.from({ length: most }, () => []);
    const lesser = [];
    const centerLng = ctx.getMap().getCenter().lng;
    show.places.filter(canShowInHistory).forEach(({ item, pos }) => {
      const at = nearestCopy(onMap(item), centerLng);
      const { x, y } = ctx.getMap().project(at);
      // Not a place that is itself under the photos or the panel
      if (x < area.x1 + width + 10 || x > area.x2 - width - 10 || y < area.y1 + height + 10 || y > area.y2 - height - 10) return;
      if (boxesOverlap({ x1: x - 8, x2: x + 8, y1: y - 8, y2: y + 8 }, panel)) return;
      const list = item.isExtra && !isToCome(item) ? lesser : stretches[Math.min(most - 1, Math.floor((pos / 1000) * most))];
      list.push({ id: item.id, item, pos, at });
    });
    [...stretches, lesser].forEach((list) => list.sort((a, b) => b.item.notability - a.item.notability));
    const pictures = new Set(); // a city and its palace can have the same one
    const places = [];
    const add = (place) => {
      const picture = place && storedPhotos.get(place.id);
      if (!place || places.length === most || pictures.has(picture)) return;
      pictures.add(picture);
      places.push(place);
    };
    for (let round = 0; places.length < most && stretches.some((list) => list.length > round); round++) {
      stretches.map((list) => list[round]).forEach(add);
    }
    lesser.forEach(add);
    places.sort((a, b) => a.pos - b.pos);
    const spots = PhotoLayout.clock({ area, taken, max: places.length });
    clearHistoryPhotos();
    show.faces = places.map((place, i) => makeHistoryPhoto(place, spots[i]));
    show.face = -1;
    markHistoryCard();
    show.ms = Math.max(HISTORY_MS, (places.length * HISTORY_PHOTO_MS) / (1 - Math.min(0.9, show.from))); // for the whole timeline
    drawHistoryLines();
  }

  function makeHistoryPhoto(place, box) {
    const { item } = place;
    const el = document.createElement("button");
    el.type = "button";
    el.className = `history-photo ${isToCome(item) ? "ahead" : ""}`;
    el.title = `${item.name} (${item.yearDisplay})`;
    Object.assign(el.style, { left: `${box.x1}px`, top: `${box.y1}px`, width: `${box.x2 - box.x1}px`, height: `${box.y2 - box.y1}px` });
    el.innerHTML = `<div class="frame-photo-card"><img src="${escapeHtml(storedPhotos.get(item.id))}" alt="" draggable="false" /><i>${escapeHtml(item.yearDisplay.replace(/^Expected /, ""))}</i><span><b>${escapeHtml(item.name)}</b></span></div>`;
    const group = document.createElementNS(SVG, "g");
    group.style.setProperty("--pin-color", markerColor(item));
    group.innerHTML = '<line class="edge" /><line /><g><circle r="6" /></g>';
    el.querySelector("img").addEventListener("error", () => [el, group].forEach((part) => part.remove()));
    el.addEventListener("click", () => openHistoryCard(item));
    [["mouseenter", true], ["mouseleave", false], ["focus", true], ["blur", false]].forEach(([type, on]) =>
      el.addEventListener(type, () => group.classList.toggle("lit", on || hasHistoryLine(el)))
    );
    historyLines.appendChild(group);
    historyLines.after(el); // under the panel
    return { ...place, box, el, group, lines: [...group.querySelectorAll("line")], dot: group.querySelector("g") };
  }

  /* The card of a place, over the show. The show waits, and goes on when the card closes */

  function openHistoryCard(item) {
    const show = historyRun;
    if (!state.selectedId) show.resume = !show.paused;
    pauseHistory(true);
    // On the side of its photo; one in the middle opens on the right
    const middle = ctx.getMap().getContainer().clientWidth / 2;
    const box = show.faces?.find((face) => face.item.id === item.id && face.box)?.box;
    const end = box ? box.x2 : ctx.getMap().project(nearestCopy(onMap(item), ctx.getMap().getCenter().lng)).x;
    detailCard.classList.toggle("on-left", show.framed && end <= middle);
    selectLandmark(item.id);
    detailCard.scrollTop = 0;
    markHistoryCard();
  }

  function closeHistoryCard() {
    markHistoryCard();
    if (historyRun.resume && historyRun.at < 1) pauseHistory(false);
    historyRun.resume = false;
  }

  // These have a line without pointing at them: the one of the open card, or else the new ones
  const hasHistoryLine = (el) => el.matches(state.selectedId ? ".open" : ".latest");

  function markHistoryCard() {
    historyRun.faces.forEach(({ item, el, group }) => {
      if (!el) return;
      el.classList.toggle("open", item.id === state.selectedId);
      group.classList.toggle("lit", hasHistoryLine(el) || el.matches(":hover"));
    });
  }

  function drawHistoryLines() {
    const { clientWidth, clientHeight } = ctx.getMap().getContainer();
    historyRun.faces.forEach((face) => {
      drawFrameLine(face, face.box);
      const { x, y } = ctx.getMap().project(face.at);
      const away = x < 0 || y < 0 || x > clientWidth || y > clientHeight || isBehindGlobe(face.at);
      face.group.classList.toggle("behind-globe", away);
      face.el.classList.toggle("far-side", away);
    });
  }

  function clearHistoryPhotos() {
    historyLines.replaceChildren();
    historyShow.querySelectorAll(".history-photo").forEach((el) => el.remove());
  }

  const hideLayersForHistory = () => HISTORY_HIDDEN.forEach((id) => ctx.getMap().getLayer(id) && ctx.getMap().setLayoutProperty(id, "visibility", "none"));

  // A click on History while the map loads is kept, and the show starts once the map is there: see mapReady
  let startWanted = false;

  function wantStart(on) {
    startWanted = on;
    historyBtn.setAttribute("aria-busy", String(on));
  }

  function mapReady() {
    if (!startWanted) return;
    wantStart(false);
    if (!currentQuiz()) startHistory();
  }

  // "replay": another region was picked during the show. It then starts again there, or, if it was paused, stays at that year
  async function startHistory(replay = null) {
    if (historyRun) return;
    if (!ctx.getMap() || !(state.styleReady || replay)) {
      if (!replay) wantStart(true);
      return;
    }
    wantStart(false);
    if (currentQuiz()) stopQuiz();
    if (state.orbiting) setOrbiting(false);
    stopTour();
    stopSpeaking();
    closeFavorites();
    setOptionsOpen(false);
    const card = replay ? replay.card : Boolean(ctx.getCountryCard() || (state.selectedId && smallCountryCards())); // comes back when the show closes
    if (state.selectedId || ctx.getCountryCard()) {
      state.selectedId = null;
      ctx.setCountryCard(null);
      renderAll();
    }
    const show = { places: [], from: 0, card, at: replay?.at || 0, ms: HISTORY_MS, clock: 0, last: null, paused: Boolean(replay?.paused), lit: -1, counted: 0, face: -1, frame: 0, marker: null, faces: [], camera: null };
    historyRun = show;
    updateAddress();
    syncAnthem();
    appShell.classList.add("history-on");
    historyShow.classList.remove("hidden");
    ["historyYear", "historyEra", "historyCount"].forEach((id) => (document.getElementById(id).textContent = "\u00a0")); // until the places are there
    historyToday = 1000;
    drawHistoryChart([]);
    const whole = state.region.slug === "all-world";
    document.getElementById("historyWhere").textContent = whole ? "The whole world" : state.region.name;
    document.getElementById("historyWorldBtn").classList.toggle("hidden", whole);
    pauseHistory(show.paused);
    ctx.getMap().resize();
    const soon = state.atlas === "vegas" ? [] : Promise.race([loadShortList("future"), new Promise((done) => setTimeout(done, DATED_WAIT_MS, []))]);
    const [future] = await Promise.all([soon, loadDatedExtras(), state.styleReady || new Promise((done) => ctx.getMap().once("style.load", done))]); // Antarctica has a map of its own
    if (historyRun !== show) return;
    const places = historyPlaces(future);
    const opened = replay?.place && places.find(({ item }) => item.id === replay.place); // its card was open
    show.places = places;
    show.from = places.length ? Math.max(0, places[0].pos / 1000 - HISTORY_LEAD) : 0; // no empty centuries first
    show.at ||= opened ? opened.pos / 1000 : show.from;
    drawHistoryChart(places);

    const world = state.region.slug === "all-world";
    // In 3D the globe turns from the ancient Near East by way of Europe to the Americas
    show.turns = world && state.is3D && !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const cam = regionCamera(state.region);
    // One card in the corner while the globe turns, as places come and go there, and on small screens
    show.framed = !show.turns && ctx.getMap().getContainer().clientWidth >= 700 && ctx.getMap().getContainer().clientHeight >= 620;
    if (show.framed) sizeHistoryRing();
    appShell.classList.toggle("history-framed", show.framed);
    const { offsetHeight, offsetTop } = historyShow.querySelector(".history-foot");
    const foot = Math.max(offsetHeight + 34, ctx.getMap().getContainer().clientHeight - offsetTop + 4);
    const view = show.framed && !ctx.isRoundMap() ? { ...historyFrameCamera(places.filter(({ item }) => !item.isExtra), foot), pitch: 0, bearing: 0 } : { center: show.turns ? historyCenter(show.at) : cam.center, zoom: cam.zoom - (world ? 0.25 : 0.35), pitch: 0, bearing: 0, padding: { top: 0, right: 0, left: 0, bottom: foot } };
    // "tour": looking straight down does not switch 3D off
    if (replay && !replay.jump && !show.turns && !ctx.isRoundMap()) ctx.getMap().flyTo({ ...view, duration: 900 }, { tour: true });
    else ctx.getMap().jumpTo(view, { tour: true });
    show.radius = view.zoom < 3 ? 2.3 : 3.6;

    updateBordersAndOverlays(); // hides what the show does without
    ctx.getMap().addSource("history", {
      type: "geojson",
      data: {
        type: "FeatureCollection",
        features: places.map(({ item, pos }) => ({
          type: "Feature",
          geometry: { type: "Point", coordinates: onMap(item) },
          properties: { step: historyStep(pos), color: isToCome(item) ? "#ffffff" : markerColor(item) },
        })),
      },
    });
    for (let i = 0; i < HISTORY_STEPS; i++) {
      ctx.getMap().addLayer({
        id: historyLayer(i),
        type: "circle",
        source: "history",
        filter: ["==", ["get", "step"], i],
        paint: {
          "circle-color": ["get", "color"],
          "circle-opacity": 0,
          "circle-opacity-transition": { duration: 250 },
          "circle-radius": 11,
          "circle-radius-transition": { duration: 1100 },
          "circle-blur": 0.9,
          "circle-blur-transition": { duration: 1100 },
          // What is to come is a ring, as on the map
          ...(isAhead(i) && { "circle-stroke-color": COLORS.future, "circle-stroke-width": 2, "circle-stroke-opacity": 0, "circle-stroke-opacity-transition": { duration: 600 } }),
        },
      });
    }

    drawHistory(show.at);
    await Promise.all([ctx.getPhotoFile(), loadPngPhotos()]);
    if (historyRun !== show) return;
    if (replay && ctx.getMap().isMoving()) await new Promise((done) => ctx.getMap().once("moveend", done));
    if (historyRun !== show) return;
    if (show.framed) frameHistory(show);
    // Else one face for each stretch of the timeline: its best-known place that has a photo
    for (let i = 0; i < HISTORY_FACES && !show.framed; i++) {
      const from = (i / HISTORY_FACES) * 1000;
      const best = places
        .filter(({ pos }) => pos >= from && pos < from + 1000 / HISTORY_FACES)
        .filter(canShowInHistory)
        .filter(({ item, pos }) => !show.turns || kmBetween([item.lng, item.lat], historyCenter(pos / 1000)) < HISTORY_NEAR_KM) // on the side in view
        .reduce((a, b) => (!a || b.item.notability > a.item.notability ? b : a), null);
      if (!best) continue;
      new Image().src = storedPhotos.get(best.item.id); // so that it is there in time
      show.faces.push(best);
    }
    drawHistory(show.at);
    show.frame = requestAnimationFrame(playHistory);
    if (opened) openHistoryCard(opened.item);
  }

  function playHistory(now) {
    const show = historyRun;
    if (!show) return;
    const passed = show.last === null ? 0 : Math.min(100, now - show.last); // a hidden tab does not skip ahead
    if (!show.paused || show.at === 1) fadeHistoryLines(passed);
    if (!show.paused && !show.dragged) {
      const second = Math.floor(show.clock / 1000);
      show.at = Math.min(1, show.at + passed / show.ms);
      drawHistory(show.at);
      if (second !== show.second) updateAddress(); // Safari only allows so many changes of the address
      show.second = second;
      if (show.at === 1) pauseHistory(true);
    }
    show.last = now;
    show.frame = requestAnimationFrame(playHistory);
  }

  // The lines of photos that have had their time go. That of the newest one stays until the next, or the end of the show
  function fadeHistoryLines(passed) {
    const show = historyRun;
    show.clock += passed;
    const over = show.faces.filter(({ until }) => until && until <= show.clock);
    if (!over.length) return;
    over.forEach((face) => (face.until = 0));
    markHistoryPhotos();
  }

  function markHistoryPhotos() {
    const show = historyRun;
    show.faces.forEach(({ el, group, until }, i) => {
      if (!el) return;
      [el, group].forEach((part) => part.classList.toggle("shown", i <= show.face));
      el.classList.toggle("latest", (i === show.face && !show.ended) || Boolean(until));
    });
    markHistoryCard();
  }

  function drawHistory(at, jump = false) {
    const show = historyRun;
    const pos = at * 1000;
    const year = historyYearAt(pos);
    const ahead = pos > historyToday;
    historyShow.classList.toggle("ahead", ahead);
    document.getElementById("historyYear").textContent = formatYear(year);
    const era = state.eras.find((e) => year >= e.start && year <= e.end) || state.eras.at(-1);
    document.getElementById("historyEra").textContent = ahead ? "What is being built now" : era?.name || "";
    document.getElementById("historyBar").style.clipPath = `inset(0 ${100 - at * 100}% 0 0)`;
    document.getElementById("historyHead").style.left = `${at * 100}%`;
    historyTrack.setAttribute("aria-valuenow", Math.round(at * 100));
    historyTrack.setAttribute("aria-valuetext", formatYear(year));
    if (show.turns) ctx.getMap().jumpTo({ center: historyCenter(at) });

    const step = at === 1 ? HISTORY_STEPS - 1 : Math.floor(at * HISTORY_STEPS) - 1;
    while (show.lit < step) {
      show.lit += 1;
      const id = historyLayer(show.lit);
      ctx.getMap().setPaintProperty(id, "circle-opacity", 0.95);
      if (isAhead(show.lit)) ctx.getMap().setPaintProperty(id, "circle-stroke-opacity", 1);
      ctx.getMap().setPaintProperty(id, "circle-radius", show.radius);
      ctx.getMap().setPaintProperty(id, "circle-blur", 0);
    }
    while (show.lit > step) { // dragged back in time
      const id = historyLayer(show.lit);
      ctx.getMap().setPaintProperty(id, "circle-opacity", 0);
      if (isAhead(show.lit)) ctx.getMap().setPaintProperty(id, "circle-stroke-opacity", 0);
      ctx.getMap().setPaintProperty(id, "circle-radius", 11);
      ctx.getMap().setPaintProperty(id, "circle-blur", 0.9);
      show.lit -= 1;
    }
    while (show.counted && at < 1 && show.places[show.counted - 1].pos > pos) show.counted -= 1;
    while (show.counted < show.places.length && (at === 1 || show.places[show.counted].pos <= pos)) show.counted += 1;
    const count = show.places.length ? `${show.counted.toLocaleString("en")} of ${show.places.length.toLocaleString("en")}` : "no";
    const withPhoto = show.framed && show.faces.length < show.places.length ? ` · ${show.faces.length} shown with a photo` : ""; // the others are only dots
    document.getElementById("historyCount").textContent = `${count} places with a known year${withPhoto}`;

    let face = show.face;
    while (face + 1 < show.faces.length && show.faces[face + 1].pos <= pos) face += 1;
    while (face >= 0 && show.faces[face].pos > pos) face -= 1;
    const ended = at === 1;
    if (show.framed && (face !== show.face || ended !== show.ended)) {
      if (face - show.face > 4) jump = true; // begins in the middle, or the window changed size
      show.faces.forEach((one, i) => {
        if (jump || i > face) one.until = 0;
        else if (i > show.face) one.until = show.clock + HISTORY_LINE_MS;
      });
      if (ended && !show.ended && face >= 0) show.faces[face].until = show.clock + HISTORY_LINE_MS;
      show.face = face;
      show.ended = ended;
      markHistoryPhotos();
    } else if (!show.framed && face !== show.face) {
      show.face = face;
      if (face >= 0) showHistoryFace(show.faces[face].item);
      else {
        historyPlace.classList.remove("shown");
        show.marker?.remove();
      }
    }
  }

  function showHistoryFace(item) {
    const show = historyRun;
    historyPlace.classList.remove("shown");
    show.marker?.remove();
    const element = document.createElement("div");
    element.className = "history-ring";
    show.marker = new maplibregl.Marker({ element }).setLngLat(onMap(item)).addTo(ctx.getMap());
    setTimeout(() => {
      if (historyRun !== show || show.faces[show.face]?.item !== item) return;
      historyPlace.innerHTML = `<img src="${escapeHtml(storedPhotos.get(item.id))}" alt="" /><span><b>${escapeHtml(item.name)}</b><small>${escapeHtml([item.yearDisplay, item.regionName].filter(Boolean).join(" · "))}</small></span>`;
      historyPlace.classList.add("shown");
    }, 180);
  }

  // The button has a picture for each of the three things it does
  function showPauseButton(does) {
    historyPauseBtn.dataset.does = historyPauseBtn.title = does;
    historyPauseBtn.setAttribute("aria-label", does);
  }

  function pauseHistory(on) {
    if (!historyRun) return;
    historyRun.paused = on;
    showPauseButton(!on ? "Pause" : historyRun.at === 1 ? "Play again" : "Continue");
    updateAddress();
  }

  function toggleHistory() {
    if (historyRun.at === 1) {
      stopHistory();
      startHistory();
    } else if (state.selectedId) {
      historyRun.resume = true;
      closeDetailBtn.click();
    } else pauseHistory(!historyRun.paused);
  }

  // Takes the show off the map, and tells how to go on with it in another region
  function clearHistory() {
    const show = historyRun;
    historyRun = null;
    cancelAnimationFrame(show.frame);
    show.marker?.remove();
    clearHistoryPhotos();
    historyPlace.classList.remove("shown");
    if (state.styleReady) {
      for (let i = 0; i < HISTORY_STEPS; i++) if (ctx.getMap().getLayer(historyLayer(i))) ctx.getMap().removeLayer(historyLayer(i));
      if (ctx.getMap().getSource("history")) ctx.getMap().removeSource("history");
    }
    const paused = show.paused && !show.resume && show.at < 1;
    return { paused, at: paused ? show.at : 0, card: show.card };
  }

  function stopHistory() {
    if (!historyRun) return;
    const { card } = clearHistory();
    if (card && !state.selectedId) ctx.setCountryCard(chosenAreaCard());
    historyShow.classList.add("hidden");
    showPauseButton("Pause");
    appShell.classList.remove("history-on", "history-framed");
    if (state.styleReady) {
      if (ctx.getMap().getLayer("atlas-gpu-points")) ctx.getMap().setLayoutProperty("atlas-gpu-points", "visibility", "visible");
      updateBordersAndOverlays();
    }
    ctx.getMap().resize();
    applySidebar();
    const cam = regionCamera(state.region);
    ctx.getMap().jumpTo({ center: cam.center, zoom: cam.zoom, pitch: state.is3D ? cam.pitch ?? 44 : 0, bearing: 0, padding: { top: 0, right: 0, bottom: 0, left: 0 } });
    renderAll();
  }

  /* Drag along the bars, or use the arrow keys, to go back and forth in time */

  function seekHistory(at) {
    if (!historyRun.frame) return; // still getting ready
    historyRun.at = Math.max(0, Math.min(1, at));
    drawHistory(historyRun.at, true);
    if (historyRun.paused || historyRun.at === 1) pauseHistory(true); // its button depends on where we are
    updateAddress();
  }

  const seekHistoryTo = (e) => {
    const { left, width } = historyTrack.getBoundingClientRect();
    seekHistory((e.clientX - left) / width);
  };

  historyTrack.addEventListener("pointerdown", (e) => {
    if (!historyRun || e.button) return;
    historyTrack.setPointerCapture(e.pointerId);
    historyRun.dragged = true;
    seekHistoryTo(e);
  });
  historyTrack.addEventListener("pointermove", (e) => historyRun?.dragged && seekHistoryTo(e));
  ["pointerup", "pointercancel"].forEach((type) => historyTrack.addEventListener(type, () => historyRun && (historyRun.dragged = false)));
  historyTrack.addEventListener("keydown", (e) => {
    const move = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[e.key];
    if (!historyRun || !move) return;
    e.preventDefault();
    e.stopPropagation(); // they move the map otherwise
    seekHistory(historyRun.at + move / HISTORY_STEPS);
  });

  const historyBtn = document.getElementById("historyBtn");
  historyBtn.addEventListener("click", () => startHistory());
  historyPauseBtn.addEventListener("click", toggleHistory);
  document.getElementById("historyWorldBtn").addEventListener("click", () => goTo("world", "all-world"));
  historyPlace.addEventListener("click", () => {
    const item = historyRun?.faces[historyRun.face]?.item;
    if (item) openHistoryCard(item);
  });
  document.getElementById("historyCloseBtn").addEventListener("click", () => {
    stopHistory();
    historyBtn.focus({ preventScroll: true });
  });

    return {
      current: () => historyRun,
      start: startHistory,
      mapReady,
      stop: stopHistory,
      clear: clearHistory,
      toggle: toggleHistory,
      closeCard: closeHistoryCard,
      hideLayers: hideLayersForHistory,
      drawLines: drawHistoryLines,
      frame: frameHistory,
      draw: drawHistory,
    };
  };
})();
