# Browser tests of the Patient cohort app

Development tooling only: nothing in this directory ships in the app or is read by the platform.

- `stand-in-host.js` provides `window.facthory` as "The app" in `docs/solution-format.md` specifies it, from JSON fixtures, and sets the theme properties for light and dark. `server.js` serves the page the platform would serve (made by `tools/inline_app.py`), the stand-ins for `/lib/react.js` and `/lib/charts.js`, and the stand-in host.
- `build-libs.js` makes the two library stand-ins into `vendor/` from the npm packages in `package.json` (React 19 bundled to the globals with esbuild; ECharts 6.1.0's distributed bundle). `package.json` is private and lists only dev packages: `esbuild` (MIT), `react` and `react-dom` (MIT), `echarts` (Apache-2.0). Their own dependencies are `scheduler` (MIT), `zrender` (BSD-3-Clause) and `tslib` (0BSD).
- The fixtures are made from the cases' expected Parquet files by `tools/make_app_fixtures.py`, plus a large case, an empty cohort, an awkward note and a cut cell.
- Playwright is already installed in the development container (`require("playwright")` works); it is not a dependency here.

```
cd tests/app && npm install && npm run libs
uv run python tools/make_app_fixtures.py        # from the repository root
cd tests/app && npm test                         # the browser tests
node screenshots.js                              # docs/app/screens/*.png
```

`vendor/`, `fixtures/`, `out/` and `node_modules/` are git-ignored. The Python tests of the format's app rules are `tests/test_app_files.py` and `tests/test_format_rules.py`; they run with `uv run pytest`.
