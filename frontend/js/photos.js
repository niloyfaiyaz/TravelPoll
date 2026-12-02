// Destination photos for trip covers (e.g. the Eiffel Tower behind a Paris trip).
// Looks the destination up on Wikipedia, then Wikivoyage, using their free public APIs (no key).
// Only real photos are used (maps and diagrams are skipped). Results are cached in the browser,
// and if nothing is found or the network is down, the cover keeps its colour gradient.

const SITES = ["en.wikipedia.org", "en.wikivoyage.org"];
const CACHE_PREFIX = "travelpoll.photo:";
const CACHE_DAYS = 14;
const pending = new Map();

const isPhoto = (url) => /\.jpe?g/i.test(url) && !/\.(svg|png|gif)/i.test(url);

function readCache(key) {
  try {
    const hit = JSON.parse(localStorage.getItem(CACHE_PREFIX + key));
    if (hit && Date.now() - hit.at < CACHE_DAYS * 86400000) return hit;
  } catch {
    /* storage unavailable */
  }
  return undefined;
}

function writeCache(key, photo) {
  try {
    localStorage.setItem(CACHE_PREFIX + key, JSON.stringify({ ...photo, at: Date.now() }));
  } catch {
    /* storage unavailable */
  }
}

async function lookup(site, title) {
  const url = `https://${site}/w/api.php?action=query&prop=pageimages&piprop=thumbnail|name&pithumbsize=1600`
    + `&redirects=1&format=json&origin=*&titles=${encodeURIComponent(title)}`;
  const res = await fetch(url);
  if (!res.ok) return null;
  const page = Object.values((await res.json()).query?.pages ?? {})[0];
  const src = page?.thumbnail?.source;
  if (!src || !isPhoto(src)) return null;
  return {
    src,
    credit: `https://${site}/wiki/File:${encodeURIComponent(page.pageimage)}`,
    source: site.includes("wikivoyage") ? "Wikivoyage" : "Wikipedia",
  };
}

/** { src, credit, source } for a destination, or null. "Tokyo, Japan" also tries "Tokyo". */
export function destinationPhoto(destination) {
  const key = destination.trim().toLowerCase();
  const cached = readCache(key);
  if (cached !== undefined) return Promise.resolve(cached.src ? cached : null);
  if (!pending.has(key)) {
    const titles = [...new Set([destination.trim(), destination.split(",")[0].trim()])];
    pending.set(key, (async () => {
      for (const site of SITES) {
        for (const title of titles) {
          const photo = await lookup(site, title).catch(() => null);
          if (photo) {
            writeCache(key, photo);
            return photo;
          }
        }
      }
      writeCache(key, { src: null });
      return null;
    })());
  }
  return pending.get(key);
}

/** Puts a photo behind every element with data-cover="<destination>" under root. */
export function applyCoverPhotos(root) {
  root.querySelectorAll("[data-cover]").forEach(async (el) => {
    const photo = await destinationPhoto(el.dataset.cover);
    if (!photo) return;
    const img = new Image();
    img.onload = () => {
      // Set every part explicitly: the cover's inline gradient used the `background` shorthand.
      el.style.backgroundImage = `linear-gradient(100deg, rgba(10, 20, 25, 0.62) 0%, rgba(10, 20, 25, 0.25) 55%, rgba(10, 20, 25, 0.1) 100%), linear-gradient(180deg, rgba(10, 20, 25, 0) 50%, rgba(10, 20, 25, 0.45) 100%), url("${photo.src}")`;
      el.style.backgroundSize = "cover";
      el.style.backgroundPosition = "center 30%"; // landmarks and skylines sit in the upper middle
      el.classList.add("has-photo");
      if (el.dataset.credit !== undefined) {
        el.insertAdjacentHTML("beforeend", `<a class="photo-credit" href="${photo.credit}" target="_blank" rel="noopener">Photo: ${photo.source}</a>`);
      }
    };
    img.src = photo.src;
  });
}
