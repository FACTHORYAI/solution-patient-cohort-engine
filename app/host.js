// The adapter to the platform's host object, window.facthory: the app's only way out. It keeps
// the rest of the app free of the host's shapes, limits reads to two at a time and turns every
// rejection into { error, table }.
window.PCA = window.PCA || {};
(function () {
  var f = window.facthory || {};
  var ERRORS = ["no_access", "no_run", "too_many", "too_fast", "unknown"];
  var PAGE = 500;

  function reject(e, table) {
    var code = e && typeof e.error === "string" && ERRORS.indexOf(e.error) >= 0 ? e.error : "unknown";
    return { error: code, table: (e && e.table) || table };
  }

  // A pool that runs at most `size` jobs at once, first in first out, `urgent` jobs first. A
  // job that is cancelled before it starts never runs.
  function createPool(size) {
    var queue = [];
    var active = 0;
    function pump() {
      while (active < size && queue.length) {
        var job = queue.shift();
        if (job.cancelled) continue;
        active += 1;
        job.start();
      }
    }
    return {
      add: function (work, urgent) {
        var job = { cancelled: false };
        job.promise = new Promise(function (resolve, rejectJob) {
          job.start = function () {
            var done = function () {
              active -= 1;
              pump();
            };
            var p;
            try {
              p = Promise.resolve(work());
            } catch (e) {
              p = Promise.reject(e);
            }
            p.then(
              function (v) { done(); resolve(v); },
              function (e) { done(); rejectJob(e); }
            );
          };
        });
        if (urgent) queue.unshift(job); else queue.push(job);
        pump();
        return job;
      },
      cancelQueued: function () {
        queue.forEach(function (job) { job.cancelled = true; });
        queue = [];
      }
    };
  }

  var pool = createPool(2);

  // One page of a table through the pool. Resolves { columns, rows, total, more, ranAt }.
  function readPage(name, options, urgent) {
    var job = pool.add(function () {
      if (typeof f.readTable !== "function") return Promise.reject({ error: "no_run", table: name });
      return Promise.resolve(f.readTable(name, options)).then(
        function (res) { return res; },
        function (e) { throw reject(e, name); }
      );
    }, urgent);
    return job;
  }

  PCA.host = {
    locale: PCA.locale,
    actions: Array.isArray(f.actions) ? f.actions.slice() : [],
    tables: Array.isArray(f.tables) ? f.tables.slice() : [],
    scheme: function () {
      return f.theme && f.theme.scheme === "dark" ? "dark" : "light";
    },
    onTheme: function (fn) {
      if (typeof f.on === "function") f.on("theme", fn);
    },
    run: function () {
      return f.run || null;
    },
    onRun: function (fn) {
      if (typeof f.on === "function") f.on("run", fn);
    },
    PAGE: PAGE,
    // Reads a table in pages of 500 until `more` is false or `maxPages` pages are read.
    // `cancelled()` is asked before each next page. Resolves the rows joined, the last page's
    // `total` and `ranAt`, and `more` for what was not read.
    readAll: function (name, extra, maxPages, cancelled, urgent) {
      var all = { columns: null, rows: [], total: 0, more: false, ranAt: null };
      function next(offset, page) {
        var options = Object.assign({ offset: offset, limit: PAGE }, extra || {});
        return readPage(name, options, urgent).promise.then(function (res) {
          all.columns = res.columns;
          all.rows = all.rows.concat(res.rows || []);
          all.total = res.total;
          all.more = !!res.more;
          all.ranAt = res.ranAt;
          if (res.more && page < maxPages && !(cancelled && cancelled())) {
            return next(offset + (res.rows || []).length, page + 1);
          }
          return all;
        });
      }
      return next(0, 1);
    },
    startRun: function (criteria) {
      if (typeof f.startRun !== "function") return Promise.reject({ error: "unknown" });
      return new Promise(function (resolve) { resolve(f.startRun(criteria)); }).then(
        function (res) { return res; },
        function (e) {
          var out = { error: ["no_access", "too_fast", "invalid", "unknown"].indexOf(e && e.error) >= 0 ? e.error : "unknown" };
          if (e && e.param) out.param = e.param;
          throw out;
        }
      );
    },
    action: function (name, payload) {
      return typeof f.action === "function" ? f.action(name, payload) === true : false;
    },
    cancelQueued: function () {
      pool.cancelQueued();
    }
  };
})();
