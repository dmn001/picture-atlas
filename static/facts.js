/* Landmark fact shard hashing, HTML escaping, and interactive fact rendering.
   Keep shardNumber() in sync with shard() in pipeline/facts.py. */
(() => {
  const SHARDS = 256;

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function shardNumber(title) {
    let total = 0;
    for (let i = 0; i < title.length; i++) total = (total * 31 + title.charCodeAt(i)) % 65521;
    return total % SHARDS;
  }

  function factFileOf(item) {
    const title = item?.wikipediaUrl?.includes("/wiki/")
      ? decodeURIComponent(item.wikipediaUrl.split("/wiki/")[1]).replaceAll("_", " ")
      : null;
    if (!title) return {};
    return { title, number: shardNumber(title) };
  }

  function renderFactsHtml(parts, architects = null) {
    if (!Array.isArray(parts) || !parts.length) return "";
    return parts
      .map((part) => {
        if (part.startsWith("designed by ")) {
          const namesStr = part.slice("designed by ".length);
          const names =
            Array.isArray(architects) && architects.length
              ? architects.filter(Boolean)
              : namesStr.split(/,\s+|\s+and\s+/).filter(Boolean);
          const btns = names.map(
            (n) =>
              `<button type="button" class="fact-link" data-fact-kind="architect" data-fact-name="${escapeHtml(n)}" title="Show all landmarks designed by ${escapeHtml(n)}">${escapeHtml(n)}</button>`
          );
          const joined = btns.length === 1 ? btns[0] : `${btns.slice(0, -1).join(", ")} and ${btns.at(-1)}`;
          return `designed by ${joined}`;
        }
        if (!/^\d|^up to /i.test(part)) {
          return `<button type="button" class="fact-link" data-fact-kind="style" data-fact-name="${escapeHtml(part)}" title="Show all landmarks in ${escapeHtml(part)}">${escapeHtml(part)}</button>`;
        }
        return escapeHtml(part);
      })
      .join(" · ");
  }

  globalThis.AtlasFacts = { SHARDS, escapeHtml, shardNumber, factFileOf, renderFactsHtml };
})();
