// Builds the stand-ins for the platform's two libraries into vendor/ (git-ignored):
//   vendor/react.js   React 19 and ReactDOM (with createRoot) as the globals React and ReactDOM
//   vendor/charts.js  the distributed ECharts bundle (6.1.0, the version the platform serves)
// Dev tooling only. Run `npm install` in this directory first.
const fs = require("node:fs");
const path = require("node:path");
const esbuild = require("esbuild");

const out = path.join(__dirname, "vendor");
fs.mkdirSync(out, { recursive: true });

const entry = `
  import * as React from "react";
  import * as ReactDOMBase from "react-dom";
  import * as Client from "react-dom/client";
  window.React = React;
  window.ReactDOM = Object.assign({}, ReactDOMBase, Client);
`;

esbuild.buildSync({
  stdin: { contents: entry, resolveDir: __dirname, loader: "js" },
  bundle: true,
  minify: true,
  format: "iife",
  platform: "browser",
  target: "es2020",
  define: { "process.env.NODE_ENV": '"production"' },
  outfile: path.join(out, "react.js"),
  legalComments: "none",
});

const echarts = path.join(__dirname, "node_modules", "echarts");
const version = JSON.parse(fs.readFileSync(path.join(echarts, "package.json"), "utf8")).version;
if (version !== "6.1.0") throw new Error(`echarts ${version}, expected 6.1.0`);
fs.copyFileSync(path.join(echarts, "dist", "echarts.min.js"), path.join(out, "charts.js"));
console.log("built vendor/react.js and vendor/charts.js");
