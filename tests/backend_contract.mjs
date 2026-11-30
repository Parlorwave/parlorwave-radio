/* The backend contracts three panel suites check the panel against: the History page size
 * (now_playing.HISTORY_MAX) and the Lab's V2 phrase corpus that the Request Line must route
 * (backend/music_brain/tests/mix_reader_corpus.py).
 *
 * Where it is read from:
 *   - a PUBLIC integration checkout has no backend: tests/fixtures/backend_contract.json, which
 *     release/export.py generates from those same backend files at every export
 *     (release/contract_fixtures.py: the phrases and their context lines and HISTORY_MAX, nothing
 *     else -- not the corpus's expected answers, notes or library);
 *   - the source repository: the backend files themselves, the authoritative copies.
 * PW_BACKEND_CONTRACT=<file> forces a fixture (the release gate uses it to prove both readings agree).
 * The patterns are the ones release/contract_fixtures.py uses. Nothing here is ever skipped: a reading
 * that finds neither throws, and the suite fails.
 */

import { existsSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const FIXTURE = join(HERE, "fixtures", "backend_contract.json");
const BACKEND = join(HERE, "..", "..", "backend", "music_brain");

function fromSource() {
  const np = readFileSync(join(BACKEND, "now_playing.py"), "utf8");
  const src = readFileSync(join(BACKEND, "tests", "mix_reader_corpus.py"), "utf8");
  const max = Number((np.match(/^HISTORY_MAX = (\d+)/m) || [])[1]);
  const pj3 = (src.match(/^PJ3 = "([^"]+)"/m) || [])[1];
  const rows = [];
  for (const m of src.matchAll(/\(\[([^\]]*)\],\s*("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|PJ3)\s*,/g)) {
    rows.push({
      phrase: m[2] === "PJ3" ? pj3 : m[2].slice(1, -1),
      context: [...m[1].matchAll(/"((?:[^"\\]|\\.)*)"/g)].map((c) => c[1]),
      context_names_pj3: /\bPJ3\b/.test(m[1]),
    });
  }
  return { now_playing: { HISTORY_MAX: max }, mix_reader_corpus: { PJ3: pj3, rows } };
}

function fromFixture(path) {
  const doc = JSON.parse(readFileSync(path, "utf8"));
  if (doc.schema !== "parlorwave.backend_contract/1") throw new Error(`unknown contract schema in ${path}`);
  return { now_playing: doc.now_playing, mix_reader_corpus: doc.mix_reader_corpus };
}

/** Where this checkout reads the contract from, and what it says. */
export function backendContract() {
  const forced = process.env.PW_BACKEND_CONTRACT;
  if (forced) return { from: forced, ...fromFixture(forced) };
  if (existsSync(FIXTURE)) return { from: "tests/fixtures/backend_contract.json", ...fromFixture(FIXTURE) };
  if (existsSync(join(BACKEND, "now_playing.py"))) return { from: "backend source", ...fromSource() };
  throw new Error("no backend contract: neither tests/fixtures/backend_contract.json nor the backend source");
}

// `node backend_contract.mjs --dump`: the reading as JSON (the release gate compares the two).
if (process.argv[1] === fileURLToPath(import.meta.url) && process.argv.includes("--dump")) {
  const c = backendContract();
  process.stdout.write(JSON.stringify({ now_playing: c.now_playing, mix_reader_corpus: c.mix_reader_corpus }) + "\n");
}
