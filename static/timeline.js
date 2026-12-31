/* Piecewise-linear timeline slider <-> calendar year mapping and year formatting. */
(() => {
  function posToYear(pos, stops) {
    if (!stops || stops.length < 2) return 2026;
    const clamped = Math.max(0, Math.min(1000, pos));
    for (let i = 0; i < stops.length - 1; i++) {
      const a = stops[i];
      const b = stops[i + 1];
      if (clamped >= a.pos && clamped <= b.pos) {
        const t = (clamped - a.pos) / (b.pos - a.pos);
        return Math.round(a.year + t * (b.year - a.year));
      }
    }
    return stops[stops.length - 1].year;
  }

  function yearToPos(year, stops) {
    if (!stops || stops.length < 2) return 1000;
    if (year <= stops[0].year) return 0;
    const last = stops[stops.length - 1];
    if (year >= last.year) return 1000;
    for (let i = 0; i < stops.length - 1; i++) {
      const a = stops[i];
      const b = stops[i + 1];
      if (year >= a.year && year <= b.year) {
        const t = (year - a.year) / (b.year - a.year);
        return a.pos + t * (b.pos - a.pos);
      }
    }
    return 1000;
  }

  function formatYear(y) {
    if (y < 0) return `${Math.abs(y)} BC`;
    if (y < 1000) return `${y} AD`;
    return String(y);
  }

  globalThis.AtlasTimeline = { posToYear, yearToPos, formatYear };
})();
