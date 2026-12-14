// Sites the user chose to open despite a warning. Kept in storage.session, so the list lives in
// memory only and is gone when the browser closes; it is never synced or sent anywhere.

const KEY = "allowedHosts";

export function hostOf(url) {
  try { return new URL(url).hostname; } catch { return ""; }
}

async function allowedHosts() {
  const stored = await chrome.storage.session.get(KEY);
  return stored[KEY] ?? [];
}

export async function isAllowed(url) {
  return (await allowedHosts()).includes(hostOf(url));
}

export async function allow(url) {
  const hosts = await allowedHosts();
  await chrome.storage.session.set({ [KEY]: [...new Set([...hosts, hostOf(url)])] });
}
