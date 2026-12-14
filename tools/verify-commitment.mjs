// Check a published daily commitment (https://jambrowser.com/commitments/<day>.json) without trusting Jam:
//   node tools/verify-commitment.mjs <day>.json --key jam-signing.pub.pem [--proof proof.json] [--out <dir>]
// Checks that the statement matches the file, the Ed25519 signature and key id, that both timestamps stamp
// the statement's SHA-256, the epoch root's signature, and with --proof that the flag is under the root.
// --out writes <day>.ots and <day>.tsr so the timestamps themselves can be checked with other tools:
//   ots upgrade <day>.ots && ots verify -d <statement_sha256> <day>.ots               (Bitcoin, after a few hours)
//   openssl ts -verify -digest <statement_sha256> -in <day>.tsr -CAfile <TSA root>     (OpenSSL 3, not LibreSSL)
// Needs only Node; no database and no network.

import { readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { parseArgs } from "node:util";
import { pathToFileURL } from "node:url";
import { epochStatement, flagStatement, statementDigest, verifyFlag } from "./commitment.mjs";
import { keyId, verifyText } from "./signing.mjs";
import { otsDigest, tsrHasDigest } from "./timestamp.mjs";

const bytes = (b64) => new Uint8Array(Buffer.from(b64, "base64"));
const same = (a, b) => Boolean(a) && Buffer.compare(Buffer.from(a), Buffer.from(b)) === 0;

function checkEpoch(epoch, publicPem) {
  if (!epoch) return null;
  const text = epochStatement({ epoch: epoch.epoch, root: epoch.root });
  return epoch.statement === text && verifyText(publicPem, text, epoch.signature);
}

/** Each check is true, false, or null when the file has nothing to check (no timestamp, no epoch). */
export function checkCommitment(c, publicPem) {
  const text = flagStatement({ day: c.day, root: c.root, leaves: c.leaves });
  const digest = statementDigest(text);
  return {
    statement: c.statement === text,
    key: c.key_id === keyId(publicPem),
    signature: verifyText(publicPem, text, c.signature),
    ots: c.ots ? same(otsDigest(bytes(c.ots)), digest) : null,
    tsr: c.tsr ? tsrHasDigest(bytes(c.tsr), digest) : null,
    epoch: checkEpoch(c.epoch, publicPem),
  };
}

export const checkProof = (c, proof) => verifyFlag(c.root, proof);

async function writeTimestamps(c, dir) {
  if (c.ots) await writeFile(join(dir, `${c.day}.ots`), bytes(c.ots));
  if (c.tsr) await writeFile(join(dir, `${c.day}.tsr`), bytes(c.tsr));
}

async function main() {
  const { values, positionals } = parseArgs({ allowPositionals: true,
    options: { key: { type: "string" }, proof: { type: "string" }, out: { type: "string" } } });
  if (!positionals[0] || !values.key) throw new Error("usage: node tools/verify-commitment.mjs <day>.json --key <pem> [--proof f] [--out dir]");
  const c = JSON.parse(await readFile(positionals[0], "utf8"));
  const result = checkCommitment(c, await readFile(values.key, "utf8"));
  if (values.proof) result.proof = checkProof(c, JSON.parse(await readFile(values.proof, "utf8")));
  if (values.out) await writeTimestamps(c, values.out);
  const digest = Buffer.from(statementDigest(flagStatement(c))).toString("hex");
  process.stdout.write(`${JSON.stringify({ day: c.day, statement_sha256: digest, ...result })}\n`);
  if (Object.values(result).includes(false)) process.exitCode = 1;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch((e) => {
    process.stderr.write(`verify-commitment: ${e.message}\n`);
    process.exitCode = 2;
  });
}
