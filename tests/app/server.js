// A small server for the browser tests: the app's page as the platform serves it (made by
// tools/inline_app.py), the two libraries' stand-ins, and the stand-in host. It records every
// request it gets. Dev tooling only.
const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");
const { execFileSync } = require("node:child_process");

const ROOT = path.resolve(__dirname, "..", "..");
const VENDOR = path.join(__dirname, "vendor");
const FIXTURES = path.join(__dirname, "fixtures");

function readFixture(name) {
  return JSON.parse(fs.readFileSync(path.join(FIXTURES, name + ".json"), "utf8"));
}

function inlinedPage() {
  const out = path.join(__dirname, "out", "page.html");
  fs.mkdirSync(path.dirname(out), { recursive: true });
  execFileSync("python3", [path.join(ROOT, "tools", "inline_app.py"), out], { cwd: ROOT, stdio: "pipe" });
  return fs.readFileSync(out, "utf8");
}

// The page's query: fixture, locale, scheme, canRun (0/1), actions (comma list), noRun (1), cfg
// (JSON: errors, delays, startRunError, startRunDelay, alt: names of other fixtures to hold).
function startServer() {
  const page = inlinedPage();
  const requests = [];
  const server = http.createServer((req, res) => {
    const url = new URL(req.url, "http://localhost");
    requests.push(url.pathname);
    const send = (type, body, status = 200) => {
      res.writeHead(status, { "content-type": type, "cache-control": "no-store" });
      res.end(body);
    };
    if (url.pathname === "/") {
      const q = url.searchParams;
      const cfg = JSON.parse(q.get("cfg") || "{}");
      const names = [q.get("fixture") || "default", ...(cfg.alt || [])];
      const fixtures = {};
      for (const n of names) fixtures[n] = readFixture(n);
      const conf = Object.assign({}, cfg, {
        fixture: fixtures[names[0]],
        fixtures,
        locale: q.get("locale") || "en",
        scheme: q.get("scheme") || "light",
        canRun: q.get("canRun") !== "0",
        noRun: q.get("noRun") === "1",
        actions: q.has("actions") ? q.get("actions").split(",").filter(Boolean) : ["open-investigation"],
      });
      const inject =
        "<script>window.__CFG = " + JSON.stringify(conf).replace(/</g, "\\u003c") + ";</script>" +
        '<script src="/__stand-in-host.js"></script>';
      return send("text/html; charset=utf-8", page.replace("<head>", "<head>" + inject));
    }
    if (url.pathname === "/lib/react.js") return send("text/javascript", fs.readFileSync(path.join(VENDOR, "react.js")));
    if (url.pathname === "/lib/charts.js") return send("text/javascript", fs.readFileSync(path.join(VENDOR, "charts.js")));
    if (url.pathname === "/__stand-in-host.js") return send("text/javascript", fs.readFileSync(path.join(__dirname, "stand-in-host.js")));
    return send("text/plain", "not found", 404);
  });
  return new Promise((resolve) => {
    server.listen(0, "127.0.0.1", () => {
      resolve({
        origin: `http://127.0.0.1:${server.address().port}`,
        requests,
        close: () => new Promise((r) => server.close(r)),
      });
    });
  });
}

module.exports = { startServer, readFixture };
