// Serves the static export on this machine only. Usage: npm run preview [-- port]
import { readdir, readFile } from "node:fs/promises";
import http from "node:http";
import path from "node:path";

const MIME = new Map([
  ["html", "text/html; charset=utf-8"],
  ["css", "text/css"],
  ["js", "text/javascript"],
  ["json", "application/json"],
  ["md", "text/markdown; charset=utf-8"],
  ["txt", "text/plain; charset=utf-8"],
  ["svg", "image/svg+xml"],
  ["woff", "font/woff"],
  ["woff2", "font/woff2"],
]);
const out = path.resolve(import.meta.dirname, "../out");
const port = Number(process.argv[2] ?? 3000);

// The list of files is read once. Only listed files can be requested, so no path can leave out/.
const files = new Map();
for (const entry of await readdir(out, { recursive: true, withFileTypes: true })) {
  if (!entry.isFile()) continue;
  const full = path.join(entry.parentPath, entry.name);
  const url = `/${path.relative(out, full).replaceAll("\\", "/")}`;
  files.set(url, full);
  if (entry.name === "index.html") files.set(url.slice(0, -"index.html".length), full);
}

const server = http.createServer(async (request, response) => {
  const url = request.url.split("?")[0];
  if (files.has(`${url}/`)) {
    response.writeHead(308, { Location: `${url}/` }).end();
    return;
  }
  const file = files.get(url);
  const body = await readFile(file ?? files.get("/404.html"));
  const extension = file ? path.extname(file).slice(1) : "html";
  response.setHeader("Content-Type", MIME.get(extension) ?? "application/octet-stream");
  response.writeHead(file ? 200 : 404).end(body);
});
server.listen(port, "127.0.0.1", () => console.log(`http://127.0.0.1:${port}`));
