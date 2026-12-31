/* The part of the address after #, which says what is on screen: #spain/andalusia?at=37.4,-5.9,7&map=topo
   People share and bookmark these links, so old ones must keep working: add to the format, but do not
   rename or reuse anything in it. Anything at its default is left out.
   A link never changes the visitor's settings: without map, sort or view their own apply, and whoever
   keeps the map in 2D sees it flat.

     path   atlas, then the region if it is not the whole atlas; or quiz/spain, quiz/countries/europe
     at     latitude, longitude, zoom, and if not 0 the tilt and rotation. Left out: the region's own view
     flat   1 on Antarctica's page when it shows the flat map instead of the round one
     place  id of the open place; tile is where to find it if it is one of the lesser places
     history  1 while Play history is open. How far it is stays out: whoever gets the link sees it from the start
     map    topo or satellite
     kind, type, era, top, sort, view, year, q, style, architect   the group, category, era, highlight, order,
            "current view only", Time Machine year, search text, and architectural style or architect filter */
(() => {
  const MAP_NAMES = { road: "topo", satellite: "satellite" };
  // Setting -> its name in the address, and its default
  const FILTERS = { placeGroup: ["kind", "all"], filter: ["type", "all"], eraFilter: ["era", "all"], rankMode: ["top", "auto"], sortMode: ["sort", "rank"] };

  // Chat apps end a link at some punctuation, so that is encoded too
  const encode = (text) => encodeURIComponent(text).replace(/[!'()*.~]/g, (c) => `%${c.charCodeAt(0).toString(16).toUpperCase()}`);

  function quizPath(set, mode) {
    if (mode === "daily") return "quiz/daily";
    const [kind, atlas, slug] = set.split(":");
    if (kind === "photo") return "quiz/photo";
    if (kind === "regions") return `quiz/${atlas}`;
    return `quiz/${kind}${slug.startsWith("group-") ? `/${slug.slice(6)}` : ""}`;
  }

  // One pixel at this zoom needs this many decimals
  const decimals = (zoom) => Math.min(6, Math.max(1, Math.ceil(Math.log10((512 * 2 ** zoom) / 360))));

  function cameraText({ center: [lng, lat], zoom, pitch, bearing }) {
    const digits = decimals(zoom);
    const parts = [lat.toFixed(digits), lng.toFixed(digits), zoom.toFixed(2), Math.round(pitch), Math.round(bearing)].map(Number);
    while (parts.length > 3 && !parts.at(-1)) parts.pop();
    return parts.join(",");
  }

  function build(view) {
    if (view.quizSet) {
      const q = [];
      if (view.quizMode === "endless") q.push("mode=endless");
      if (MAP_NAMES[view.mapStyle]) q.push(`map=${MAP_NAMES[view.mapStyle]}`);
      return `#${quizPath(view.quizSet, view.quizMode)}${q.length ? `?${q.join("&")}` : ""}`;
    }
    const params = [];
    const add = (name, value) => params.push(`${name}=${value}`);
    if (view.camera) add("at", cameraText(view.camera));
    if (view.camera && view.flat) add("flat", 1);
    if (view.selectedId) add("place", encode(view.selectedId));
    if (view.selectedId && view.placeTile) add("tile", view.placeTile);
    if (view.history) add("history", 1);
    if (MAP_NAMES[view.mapStyle]) add("map", MAP_NAMES[view.mapStyle]);
    Object.entries(FILTERS).forEach(([key, [name, normal]]) => {
      if (view[key] && view[key] !== normal) add(name, encode(view[key]));
    });
    if (view.viewOnly) add("view", 1);
    if (typeof view.year === "number") add("year", view.year);
    if (view.search) add("q", encode(view.search));
    if (view.factFilter?.kind === "style" && view.factFilter?.name) add("style", encode(view.factFilter.name));
    else if (view.factFilter?.kind === "architect" && view.factFilter?.name) add("architect", encode(view.factFilter.name));
    return `#${view.atlas}${view.regionSlug ? `/${view.regionSlug}` : ""}${params.length ? `?${params.join("&")}` : ""}`;
  }

  function parseCamera(text) {
    const [lat, lng, zoom, pitch = 0, bearing = 0] = (text || "").split(",").map((part) => (part.trim() ? Number(part) : NaN));
    if (![lat, lng, zoom, pitch, bearing].every(Number.isFinite) || Math.abs(lat) > 90 || Math.abs(lng) > 360) return null;
    return { center: [lng, lat], zoom: Math.min(22, Math.max(0, zoom)), pitch: Math.min(75, Math.max(0, pitch)), bearing };
  }

  // Everything the address decides; null if it is not one of our links. Filters it leaves out are off.
  // The map style, order and "current view only" are only there if the address has them.
  function parse(hash) {
    const [path, query = ""] = hash.replace(/^#/, "").replace(/%3F/i, "?").split(/\?(.*)/s);
    if (!/^[a-z0-9-]+(\/[a-z0-9-]+){0,2}$/.test(path)) return null;
    const params = new URLSearchParams(query);
    let [atlas, regionSlug = null] = path.split("/");
    let quizSet = null;
    let quizMode = null;
    let quizSetup = false;
    if (atlas === "quiz") {
      const [, kind = "", continent] = path.split("/");
      if (!kind) {
        atlas = "world";
        regionSlug = null;
        quizSetup = true;
      } else if (kind === "daily") {
        atlas = "world";
        regionSlug = null;
        quizSet = "photo:world:all-world";
        quizMode = "daily";
      } else if (kind === "photo") {
        atlas = "world";
        regionSlug = null;
        quizSet = "photo:world:all-world";
        quizMode = params.get("mode") === "endless" ? "endless" : "classic";
      } else {
        const world = kind === "countries" || kind === "capitals";
        atlas = world ? "world" : kind;
        regionSlug = world && continent ? `group-${continent}` : null;
        quizSet = world ? `${kind}:world:${regionSlug || "all-world"}` : `regions:${kind}:all-${kind}`;
        quizMode = params.get("mode") === "endless" ? "endless" : null;
      }
    }
    const camera = quizSet ? null : parseCamera(params.get("at"));
    const year = /^-?\d{1,5}$/.test(params.get("year") || "") ? Number(params.get("year")) : null;
    const style = params.get("style");
    const architect = params.get("architect");
    const view = {
      atlas,
      regionSlug,
      quizSet,
      quizMode,
      quizSetup,
      camera,
      flat: params.get("flat") === "1",
      selectedId: params.get("place") || null,
      placeTile: params.get("tile") || null,
      history: !quizSet && params.get("history") === "1",
      year,
      timeMachine: year !== null,
      sliderPos: 1000, // set from the year once the atlas is known
      search: params.get("q") || "",
      factFilter: style ? { kind: "style", name: style } : architect ? { kind: "architect", name: architect } : null,
    };
    Object.entries(FILTERS).forEach(([key, [name, normal]]) => {
      view[key] = params.get(name) || normal;
    });
    if (!params.has("sort")) delete view.sortMode;
    if (params.get("view") === "1") view.viewOnly = true;
    const mapStyle = Object.keys(MAP_NAMES).find((style) => MAP_NAMES[style] === params.get("map"));
    if (mapStyle) view.mapStyle = mapStyle;
    return view;
  }

  /* Some 12,000 places have a page of their own, /place/<slug>: see pipeline/place_pages.py. A link to it shows the photo and
     name of the place where it is shared. What is on the map comes after map=, the last part, and the page goes on to it */

  // Letters that are one of their own, and not a letter with a mark. Keep in sync with slugify in pipeline/place_pages.py
  const LETTERS = { ß: "ss", æ: "ae", Æ: "ae", œ: "oe", Œ: "oe", ø: "o", Ø: "o", đ: "d", Đ: "d", ð: "d", Ð: "d", þ: "th", Þ: "th", ł: "l", Ł: "l", ı: "i", ə: "e", Ə: "e", ħ: "h", Ħ: "h", ŋ: "n" };

  function pageSlug(title) {
    const plain = title.replace(/[^\x00-\x7f]/g, (letter) => LETTERS[letter] ?? letter).normalize("NFKD").replace(/[^\x00-\x7f]/g, "");
    return plain.toLowerCase().replaceAll("'", "").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  }

  const pageLink = (slug, link) => `/place/${slug}?map=${link.replace(/^#/, "")}`;

  globalThis.AtlasLinks = { build, parse, pageSlug, pageLink };
})();
