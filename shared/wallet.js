// No wallet or contract support in this repository: a stub with the exports canonical.js, linked.js, text.js,
// mask.js and listing.js expect, so those files stay identical to the prototype's. Keep this file
// when copying shared modules from the prototype.

/** Wallet lists counted as strong sources (shared/listing.js): none. */
export const WALLET_STRONG_SOURCES = [];

/** Display names of wallet-only lists (shared/text.js): none. */
export const WALLET_SOURCE_NAMES = {};

/** Never a wallet target. */
export const parseWallet = () => null;

/** No wallet addresses are extracted from page text. */
export const walletsInText = () => [];

/** No wallet display form. */
export const maskWallet = () => null;
