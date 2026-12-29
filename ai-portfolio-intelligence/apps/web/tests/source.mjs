/** Collects the texts the UI translates, for the dictionary test. */
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

const ROOT = join(import.meta.dirname, "..");

function files(folder) {
  return readdirSync(join(ROOT, folder), { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile() && /\.tsx?$/.test(entry.name))
    .map((entry) => join(entry.parentPath, entry.name));
}

/** String literals in the first argument of the call whose "(" is at `start`. */
function firstArgument(source, start) {
  const texts = [];
  for (let depth = 1, index = start + 1; index < source.length && depth > 0; index += 1) {
    const char = source[index];
    if (char === '"') {
      let end = index + 1;
      while (source[end] !== '"') end += source[end] === "\\" ? 2 : 1;
      texts.push(JSON.parse(source.slice(index, end + 1)));
      index = end;
    } else if (char === "(") depth += 1;
    else if (char === ")") depth -= 1;
    else if ((char === "," && depth === 1) || char === "`" || char === "/") break;
  }
  return texts;
}

export function translatedTexts() {
  const found = new Set(JSON.parse(readFileSync(join(ROOT, "lib/suggestions.json"), "utf8")));
  for (const file of [...files("app"), ...files("components")]) {
    const source = readFileSync(file, "utf8");
    for (const match of source.matchAll(/(?<![\w.])t\(/g)) for (const text of firstArgument(source, match.index + match[0].length - 1)) found.add(text);
    // Texts kept in constants and translated where they are shown.
    for (const [, body] of source.matchAll(/^(?:export )?const (?:NAVIGATION|SETTINGS|LIMITS|RULES|PROVIDERS)\b([\s\S]*?);$/gm)) {
      for (const [, name, text] of body.matchAll(/(?:(\w+): )?"((?:[^"\\]|\\.)*)"/g)) {
        if (!["href", "words", "name"].includes(name ?? "") && /^[A-Z].*[a-z]/.test(text)) found.add(JSON.parse(`"${text}"`));
      }
    }
  }
  return [...found].filter((text) => /[A-Za-z]{2}/.test(text));
}
