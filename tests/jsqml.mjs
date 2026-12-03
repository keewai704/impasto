#!/usr/bin/env node
// Run one function, or one property's expression, out of a QML file.
//
//   node jsqml.mjs  < request.json  > answers.json
//
// { "file": "…/NotificationService.qml", "kind": "function", "name": "siteIcon",
//   "stubs": { "Theme": "({ appIcon: name => … })" },
//   "cases": [[ "arg" ], [ "other" ]] }
//
// The QML source is read, never copied: the function is cut out of the file
// by its braces and given to Node with the stubs the caller names. QML's
// parameter and return types are stripped, since they are not JavaScript.

import { readFileSync } from "node:fs";

const request = JSON.parse(readFileSync(0, "utf8"));

function matching(text, start, open, close) {
  let depth = 0;
  for (let index = start; index < text.length; index += 1) {
    const character = text[index];
    if (character === '"' || character === "'" || character === "\u0060") {
      const quote = character;
      index += 1;
      while (index < text.length && text[index] !== quote) {
        if (text[index] === "\\") index += 1;
        index += 1;
      }
      continue;
    }
    if (character === "/" && text[index + 1] === "/") {
      while (index < text.length && text[index] !== "\n") index += 1;
      continue;
    }
    if (character === open) depth += 1;
    else if (character === close) {
      depth -= 1;
      if (depth === 0) return index;
    }
  }
  throw new Error(`unbalanced ${open}${close} from ${start}`);
}

function stripTypes(header) {
  // "a: string, b?: int" -> "a, b"; ": string" after the parens goes too.
  return header.replace(/:\s*[A-Za-z_][A-Za-z0-9_.]*(\s*\[\])?/g, "");
}

function cutFunction(text, name) {
  const at = text.indexOf(`function ${name}(`);
  if (at < 0) throw new Error(`no function ${name} in the file`);
  const open = text.indexOf("(", at);
  const close = matching(text, open, "(", ")");
  const parameters = stripTypes(text.slice(open + 1, close));
  const bodyOpen = text.indexOf("{", close);
  const bodyClose = matching(text, bodyOpen, "{", "}");
  const body = text.slice(bodyOpen + 1, bodyClose);
  return `function ${name}(${parameters}) {${body}}`;
}

function cutProperty(text, name) {
  const pattern = new RegExp(`\\bproperty\\s+[A-Za-z_][A-Za-z0-9_.]*\\s+${name}\\s*:`);
  const found = pattern.exec(text);
  if (!found) throw new Error(`no property ${name} in the file`);
  const start = found.index + found[0].length;
  const indent = /^[ \\t]*/.exec(text.slice(text.lastIndexOf("\n", found.index) + 1))[0].length;
  const lines = text.slice(start).split("\n");
  const taken = [lines[0]];
  for (const line of lines.slice(1)) {
    if (line.trim() === "") break;
    const deeper = /^[ \t]*/.exec(line)[0].length > indent;
    if (!deeper) break;
    taken.push(line);
  }
  return taken.join("\n").trim();
}

const text = readFileSync(request.file, "utf8");
const expression = request.kind === "function"
  ? cutFunction(text, request.name)
  : cutProperty(text, request.name);

const names = Object.keys(request.stubs ?? {});
const values = names.map(name => (0, eval)(`(${request.stubs[name]})`));
const build = new Function(...names, `return (${expression});\n`);
const made = build(...values);

const answers = request.cases.map(one => {
  try {
    return { value: request.kind === "function" ? made(...one) : made };
  } catch (error) {
    return { error: String(error && error.message || error) };
  }
});
process.stdout.write(JSON.stringify(answers));
