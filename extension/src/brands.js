// The brand list and popular sites for the look-alike check (shared/lookalike.js), loaded once from the
// extension's own files with fetch, which works in every browser (JSON imports do not yet).

import { buildIndex } from "./shared/lookalike.js";

let index;
const load = async (file) => (await fetch(chrome.runtime.getURL(`shared/${file}`))).json();

/** The look-alike index, or null if the files could not be read (the list check still runs). */
export const loadBrands = () => (index ??= Promise.all([load("brands.json"), load("popular-domains.json")])
  .then(([brands, popular]) => buildIndex(brands, popular))
  .catch(() => null));
