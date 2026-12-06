// The stand-in for the platform's host object, window.facthory, as "The app" in
// docs/solution-format.md specifies it, over JSON fixtures. It also sets the theme properties.
// Test controls are on window.__host. Dev tooling only; nothing here ships in the app.
(function () {
  var C = window.__CFG;
  var LIGHT = {
    "--fh-bg": "#ffffff", "--fh-bg-secondary": "#f5f6f8", "--fh-border": "#d9dce1",
    "--fh-divider": "#e8eaee", "--fh-text": "#1a1d23", "--fh-text-secondary": "#5b6270",
    "--fh-primary": "#2563eb", "--fh-error": "#c62828", "--fh-blue": "#2f6fed",
    "--fh-green": "#1a7f4b", "--fh-grey": "#6b7280", "--fh-orange": "#c2570c",
    "--fh-red": "#c62828", "--fh-yellow": "#a16207",
    "--fh-font": "Inter, system-ui, -apple-system, 'Segoe UI', sans-serif",
    "--fh-font-mono": "ui-monospace, monospace", "--fh-shadow": "0 1px 2px rgba(0,0,0,.08)"
  };
  var DARK = Object.assign({}, LIGHT, {
    "--fh-bg": "#0f1115", "--fh-bg-secondary": "#181b22", "--fh-border": "#343a46",
    "--fh-divider": "#242933", "--fh-text": "#e8eaed", "--fh-text-secondary": "#a3abb8",
    "--fh-primary": "#6ea1ff", "--fh-error": "#ff8a80", "--fh-blue": "#7aa8ff",
    "--fh-green": "#5fd397", "--fh-grey": "#98a1b0", "--fh-orange": "#f0924f",
    "--fh-red": "#ff8a80", "--fh-yellow": "#e3b341", "--fh-shadow": "0 1px 2px rgba(0,0,0,.5)"
  });

  var fixtures = C.fixtures;
  var listeners = { run: [], theme: [] };
  var inflight = 0;
  var control = {
    log: [],            // every readTable call: { name, options, ranAt, at }
    startRuns: [],      // every startRun call: { criteria, activation }
    actions: [],        // every action call: { name, payload }
    maxInflight: 0,
    delays: C.delays || {},       // table name -> ms before the answer
    errors: JSON.parse(JSON.stringify(C.errors || {})), // table name -> codes to fail with, in turn
    startRunError: C.startRunError || null,  // a code startRun rejects with
    startRunDelay: C.startRunDelay || 0,
    fixture: C.fixture
  };
  window.__host = control;

  function applyTheme(scheme) {
    var props = scheme === "dark" ? DARK : LIGHT;
    Object.keys(props).forEach(function (k) { document.documentElement.style.setProperty(k, props[k]); });
    document.documentElement.setAttribute("data-theme", scheme);
    document.documentElement.style.colorScheme = scheme;
  }

  var state = {
    scheme: C.scheme || "light",
    run: C.noRun ? null : { criteria: Object.assign({}, control.fixture.criteria), ranAt: control.fixture.ranAt, canRun: C.canRun !== false }
  };
  applyTheme(state.scheme);

  function emit(name) {
    listeners[name].slice().forEach(function (fn) { fn(); });
  }
  function later(ms, fn) {
    return new Promise(function (resolve, reject) {
      setTimeout(function () {
        try { resolve(fn()); } catch (e) { reject(e); }
      }, ms);
    });
  }

  var host = {
    locale: C.locale || "en",
    tables: control.fixture.declared.slice(),
    actions: (C.actions || []).slice(),
    on: function (name, fn) { listeners[name].push(fn); },
    readTable: function (name, options) {
      options = options || {};
      var snapshot = control.fixture;
      var run = state.run;
      var ranAt = run ? run.ranAt : null;
      control.log.push({ name: name, options: JSON.parse(JSON.stringify(options)), ranAt: ranAt, at: Date.now() });
      inflight += 1;
      control.maxInflight = Math.max(control.maxInflight, inflight);
      var wait = control.delays[name] || 0;
      return later(wait, function () {
        inflight -= 1;
        if (snapshot.declared.indexOf(name) < 0) throw { error: "unknown", table: name };
        var queued = control.errors[name];
        if (queued && queued.length) {
          var code = queued.shift();
          if (code) throw { error: code, table: name };
        }
        if (!run) throw { error: "no_run", table: name };
        if (options.limit > 500) throw { error: "unknown", table: name };
        var table = snapshot.tables[name];
        var rows = table.rows;
        var total = table.total;
        if (options.where) {
          if (options.where.column !== snapshot.keys[name]) throw { error: "unknown", table: name };
          var at = table.columns.map(function (c) { return c.name; }).indexOf(options.where.column);
          rows = rows.filter(function (r) { return r[at] === options.where.value; });
          total = rows.length;
        }
        var offset = options.offset || 0;
        var limit = options.limit || 100;
        var page = rows.slice(offset, offset + limit);
        return {
          columns: table.columns,
          rows: JSON.parse(JSON.stringify(page)),
          total: total,
          more: offset + page.length < total,
          ranAt: C.ranAtMillis && ranAt ? new Date(ranAt).toISOString() : ranAt
        };
      }).then(function (v) { return v; }, function (e) {
        throw e;
      });
    },
    startRun: function (criteria) {
      // the platform lets a run start only from the viewer's own click
      var active = navigator.userActivation ? navigator.userActivation.isActive : false;
      control.startRuns.push({ criteria: JSON.parse(JSON.stringify(criteria)), activation: active });
      if (C.startRunThrows) throw new Error("startRun threw instead of rejecting");
      return later(control.startRunDelay, function () {
        if (!active) throw { error: "unknown" };
        if (control.startRunError) {
          var e = { error: control.startRunError };
          if (control.startRunError === "invalid") e.param = control.startRunParam || "primary_drug";
          throw e;
        }
        return { state: "running" };
      });
    },
    action: function (name, payload) {
      control.actions.push({ name: name, payload: payload });
      return host.actions.indexOf(name) >= 0;
    }
  };
  Object.defineProperty(host, "run", { get: function () { return state.run; }, enumerable: true });
  Object.defineProperty(host, "theme", { get: function () { return { scheme: state.scheme }; }, enumerable: true });
  window.facthory = host;

  // Test controls
  control.setScheme = function (scheme) {
    state.scheme = scheme;
    applyTheme(scheme);
    emit("theme");
  };
  // The host shows another run but has not told the app yet (no "run" event): an answer to a read
  // made now carries the new ranAt. control.announce() then fires the event.
  control.switchSilently = function (name, ranAt) {
    control.fixture = fixtures[name];
    state.run = { criteria: Object.assign({}, fixtures[name].criteria), ranAt: ranAt, canRun: state.run.canRun };
  };
  control.announce = function () { emit("run"); };
  // Show another run: its fixture's tables, a new ranAt, then fire "run".
  control.showRun = function (name, ranAt, canRun) {
    control.fixture = fixtures[name];
    state.run = { criteria: Object.assign({}, fixtures[name].criteria), ranAt: ranAt, canRun: canRun === undefined ? state.run.canRun : canRun };
    emit("run");
  };
})();
