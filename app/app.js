// The entry: the strip, the five sections and the footer, and the loading of the tables.
(function () {
  var h = PCA.ui.h;
  var t = PCA.t;
  var u = PCA.util;
  var host = PCA.host;
  var ORDER = ["narrowing", "cohort", "makeup", "connections"];
  var RETRY_MS = 5000;
  var GRAPH_PAGES = 60;
  var EVIDENCE_PAGES = 40;

  // The same moment, however the host spells it.
  function sameTime(a, b) {
    return a === b || (a && b && Date.parse(a) === Date.parse(b));
  }

  function isRetryable(code) {
    return code === "too_many" || code === "too_fast";
  }

  // The state of one table: { status: "loading" | "ok" | "error", data, code, table, exhausted }.
  var LOADING = { status: "loading" };

  function App() {
    var runState = React.useState(host.run());
    var run = runState[0];
    var scheme = React.useState(host.scheme());
    var tables = React.useState({});
    var selected = React.useState(null);
    var evidence = React.useState({ subject: null, state: LOADING });
    var ranAt = run ? run.ranAt : null;

    // The newest run, for dropping a response that belongs to an older one.
    var newest = React.useRef(ranAt);
    newest.current = ranAt;
    var generation = React.useRef(0);
    var timers = React.useRef([]);
    var attempts = React.useRef({});

    React.useEffect(function () {
      host.onRun(function () {
        var next = host.run();
        runState[1](next ? Object.assign({}, next) : null); // a copy: a changed run is always a new state
      });
      host.onTheme(function () { scheme[1](host.scheme()); });
      document.documentElement.lang = PCA.locale;
      document.title = t("appTitle");
    }, []);

    function setTable(name, state) {
      tables[1](function (all) { return Object.assign({}, all, (function () { var o = {}; o[name] = state; return o; })()); });
    }

    // Reads one table (every page it needs) for the run of `gen` and records the outcome.
    function load(name, gen, manual) {
      if (gen !== generation.current) return;
      setTable(name, LOADING);
      var pages = name === "connections" ? GRAPH_PAGES : 1;
      var stale = function () { return gen !== generation.current; };
      host.readAll(name, null, pages, stale, false).then(
        function (res) {
          if (stale() || !sameTime(res.ranAt, newest.current)) return;
          setTable(name, { status: "ok", data: res });
        },
        function (e) {
          if (stale()) return;
          var code = e && e.error ? e.error : "unknown";
          var tried = attempts.current[name] || 0;
          attempts.current[name] = tried + 1;
          if (isRetryable(code) && tried === 0 && !manual) {
            setTable(name, { status: "error", code: code, table: e.table || name, exhausted: false });
            timers.current.push(setTimeout(function () { load(name, gen, false); }, RETRY_MS));
          } else {
            setTable(name, { status: "error", code: code, table: e.table || name, exhausted: true });
          }
        }
      );
    }

    // Another run is on show: forget what was read and read again, in order.
    React.useEffect(function () {
      generation.current += 1;
      var gen = generation.current;
      host.cancelQueued();
      timers.current.forEach(clearTimeout);
      timers.current = [];
      attempts.current = {};
      selected[1](null);
      evidence[1]({ subject: null, state: LOADING });
      tables[1]({});
      if (!run) return;
      ORDER.forEach(function (name) { load(name, gen, false); });
    }, [ranAt]);

    // The patient on show: read their evidence, at once and before the rest of the queue.
    function loadEvidence(subject, gen, manual) {
      if (gen !== generation.current || selectedRef.current !== subject) return;
      evidence[1]({ subject: subject, state: LOADING });
      var stale = function () {
        return gen !== generation.current || selectedRef.current !== subject;
      };
      host.readAll("evidence", { where: { column: "subject_id", value: subject } }, EVIDENCE_PAGES, stale, true).then(
        function (res) {
          if (stale() || !sameTime(res.ranAt, newest.current)) return;
          evidence[1]({ subject: subject, state: { status: "ok", data: res } });
        },
        function (e) {
          if (stale()) return;
          var code = e && e.error ? e.error : "unknown";
          var tried = attempts.current["evidence:" + subject] || 0;
          attempts.current["evidence:" + subject] = tried + 1;
          if (isRetryable(code) && tried === 0 && !manual) {
            evidence[1]({ subject: subject, state: { status: "error", code: code, table: e.table || "evidence", exhausted: false } });
            timers.current.push(setTimeout(function () { loadEvidence(subject, gen, false); }, RETRY_MS));
          } else {
            evidence[1]({ subject: subject, state: { status: "error", code: code, table: e.table || "evidence", exhausted: true } });
          }
        }
      );
    }
    var selectedRef = React.useRef(null);
    selectedRef.current = selected[0];
    React.useEffect(function () {
      if (selected[0] && run) loadEvidence(selected[0], generation.current, false);
    }, [selected[0]]);

    function select(subject) {
      delete attempts.current["evidence:" + subject]; // a patient chosen again gets the automatic retry again
      selected[1](subject);
    }

    var narrow = PCA.ui.useMedia("(max-width: 767px)");
    var narrowing = tables[0].narrowing;
    var last = null;
    if (narrowing && narrowing.status === "ok") {
      last = narrowing.data.rows.slice().sort(function (a, b) { return u.toNumber(a[0]) - u.toNumber(b[0]); }).pop();
    }
    var emptyCohort = !!last && u.toNumber(last[2]) === 0;
    var themeVersion = scheme[0];
    var drug = run ? u.cellText((run.criteria || {}).primary_drug) : "";

    function retry(name) {
      attempts.current[name] = 1;
      load(name, generation.current, true);
    }
    function part(name, height, render) {
      var s = tables[0][name];
      if (!run) return h(PCA.ui.ErrorBox, { state: { code: "no_run" }, height: height });
      if (s && s.status === "ok") return render(s.data);
      return PCA.ui.pending(s, name, height, function () { retry(name); });
    }

    React.useEffect(function () {
      if (emptyCohort) host.cancelQueued(); // nothing more is needed for a cohort of nobody
    }, [emptyCohort]);

    var criteriaBody = run
      ? h(PCA.Criteria, { run: run, ranAt: ranAt })
      : h(PCA.ui.ErrorBox, { state: { code: "no_run" }, height: 56 });

    var canInvestigate = host.actions.indexOf("open-investigation") >= 0;
    var investigate = canInvestigate
      ? h("button", {
          type: "button", className: "btn btn-link",
          onClick: function () { host.action("open-investigation", selected[0] ? { subject_id: selected[0] } : {}); }
        }, t("openInvestigation"))
      : null;

    var evidenceBody;
    if (!selected[0]) {
      evidenceBody = h("div", { className: "quiet quiet-none" },
        h("p", { className: "quiet-title" }, t("noPatientTitle")),
        h("p", { className: "quiet-text" }, t("noPatientText")));
    } else if (evidence[0].subject !== selected[0] || evidence[0].state.status === "loading") {
      evidenceBody = h(PCA.ui.LoadingBox, { height: 200 });
    } else if (evidence[0].state.status === "error") {
      evidenceBody = h(PCA.ui.ErrorBox, { state: evidence[0].state, table: "evidence", height: 200, onRetry: function () {
        attempts.current["evidence:" + selected[0]] = 1;
        loadEvidence(selected[0], generation.current, true);
      } });
    } else {
      evidenceBody = h(PCA.Evidence, { data: evidence[0].state.data, subject: selected[0] });
    }

    return h(React.Fragment, null,
      h("header", { className: "strip" }, h("h1", null, t("appName"))),
      h("main", { className: "page" },
        h(PCA.ui.Section, { id: "criteria", title: t("criteria") }, criteriaBody),
        h(PCA.ui.Section, { id: "narrows", title: t("narrows") },
          h("p", { className: "intro" }, t("narrowsIntro")),
          part("narrowing", narrow ? 176 : 132, function (data) { return h(PCA.Narrowing, { rows: data.rows, drug: drug, themeVersion: themeVersion }); })),
        emptyCohort
          ? h(PCA.ui.Quiet, { kind: "empty", height: 120 }, h("p", { className: "quiet-text" }, t("emptyCohort")))
          : h(React.Fragment, null,
              h(PCA.ui.Section, { id: "who", title: t("who") },
                h("p", { className: "intro" }, t("whoNote")),
                part("makeup", 190, function (data) { return h(PCA.Makeup, { rows: data.rows, themeVersion: themeVersion }); }),
                part("cohort", 220, function (data) { return h(PCA.CohortTable, { data: data, selected: selected[0], onSelect: select }); })),
              h("div", { className: "split-wrap" }, h("div", { className: "split" },
                h(PCA.ui.Section, { id: "connections", title: t("connections"), aside: investigate, className: "split-main" },
                  h("p", { className: "intro" }, t("connIntro")),
                  part("connections", narrow ? 360 : 400, function (data) { return h(PCA.Connections, { data: data, selected: selected[0], onSelect: select, themeVersion: themeVersion }); })),
                h(PCA.ui.Section, { id: "evidence", title: t("evidence"), className: "split-side" }, evidenceBody))))),
      h("footer", { className: "foot-line" }, h("p", null, t("footer"))));
  }

  var root = ReactDOM.createRoot(document.getElementById("root"));
  root.render(h(App));
})();
