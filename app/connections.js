// Section 4: connections. An ECharts graph of the rows of `connections`: drugs are rounded
// rectangles, patients circles. The positions come from a small fixed layout, so that selecting
// a patient changes only styles and nothing moves.
(function () {
  var h = PCA.ui.h;
  var t = PCA.t;
  var u = PCA.util;
  var ALT_EDGES = 100;
  // The stylesheet's breakpoint between the narrow and the wide layout.
  var NARROW_QUERY = "(max-width: 767px)";
  // A graph of at most this many nodes labels all its patients; a larger one labels only the
  // selected patient and the drugs. The wide layout has room for more labels than the narrow one.
  // The rest are drawn on pointer hover and on keyboard focus.
  var LABEL_ALL_MAX = 12;
  var LABEL_ALL_MAX_WIDE = 40;

  // The columns of `connections` are read by name: source_id, source_label, source_type,
  // target_id, target_label, target_type, relationship, source_connections, target_connections
  // and nodes_total.
  function build(data) {
    var index = {};
    data.columns.forEach(function (c, i) { index[c.name] = i; });
    var nodes = [];
    var byId = {};
    var edges = [];
    var total = 0;
    function node(id, label, type) {
      if (!byId[id]) {
        byId[id] = { id: id, label: label, type: type, i: nodes.length };
        nodes.push(byId[id]);
      }
      return byId[id];
    }
    data.rows.forEach(function (row) {
      var get = function (name) { return u.cellText(row[index[name]]); };
      var s = node(get("source_id"), get("source_label"), get("source_type"));
      var d = node(get("target_id"), get("target_label"), get("target_type"));
      edges.push({ s: s, d: d, relationship: get("relationship") });
      total = Math.max(total, u.toNumber(row[index.nodes_total]));
    });
    nodes.forEach(function (n) {
      // a patient's id in the cohort table is the node's key, which follows "<type>:"
      n.subjectId = n.id.indexOf(n.type + ":") === 0 ? n.id.slice(n.type.length + 1) : n.label;
    });
    return { nodes: nodes, edges: edges, total: total };
  }

  // A fixed, repeatable force layout: nodes start on rings by index, edges pull, nodes push.
  function layout(graph) {
    var n = graph.nodes.length;
    var x = new Array(n);
    var y = new Array(n);
    var i, j, k;
    for (i = 0; i < n; i++) {
      var ring = graph.nodes[i].type === "Drug" ? 60 : 160 + ((i * 7) % 5) * 12;
      var angle = (2 * Math.PI * i) / Math.max(n, 1);
      x[i] = Math.cos(angle) * ring;
      y[i] = Math.sin(angle) * ring;
    }
    for (var step = 0; step < 220; step++) {
      var alpha = 1 - step / 220;
      var fx = new Array(n).fill(0);
      var fy = new Array(n).fill(0);
      for (i = 0; i < n; i++) {
        for (j = i + 1; j < n; j++) {
          var dx = x[i] - x[j];
          var dy = y[i] - y[j];
          var d2 = dx * dx + dy * dy + 0.5;
          var both = graph.nodes[i].type === "Drug" && graph.nodes[j].type === "Drug";
          var f = (both ? 14000 : 1400) / d2;
          fx[i] += dx * f; fy[i] += dy * f;
          fx[j] -= dx * f; fy[j] -= dy * f;
        }
      }
      for (k = 0; k < graph.edges.length; k++) {
        var a = graph.edges[k].s.i;
        var b = graph.edges[k].d.i;
        var ex = x[b] - x[a];
        var ey = y[b] - y[a];
        var dist = Math.sqrt(ex * ex + ey * ey) + 0.01;
        var pull = (dist - 50) * 0.04;
        fx[a] += (ex / dist) * pull; fy[a] += (ey / dist) * pull;
        fx[b] -= (ex / dist) * pull; fy[b] -= (ey / dist) * pull;
      }
      for (i = 0; i < n; i++) {
        fx[i] -= x[i] * 0.012; fy[i] -= y[i] * 0.012;
        var m = Math.sqrt(fx[i] * fx[i] + fy[i] * fy[i]);
        var cap = 12 * alpha + 0.5;
        if (m > cap) { fx[i] = (fx[i] / m) * cap; fy[i] = (fy[i] / m) * cap; }
        x[i] += fx[i]; y[i] += fy[i];
      }
    }
    return { x: x, y: y };
  }

  var MARGIN = { top: 46, bottom: 30, left: 44, right: 44 };

  // The layout stretched to fill the chart's drawing box exactly. The chart fits its nodes to the
  // box with a separate scale for each axis, so symbols would be squashed unless the nodes
  // already span the box: then both scales are 1.
  function fit(pos, box) {
    function span(values, size) {
      var lo = Math.min.apply(null, values);
      var hi = Math.max.apply(null, values);
      var range = hi - lo;
      return values.map(function (v) { return range > 0 ? ((v - lo) / range) * size : size / 2; });
    }
    return { x: span(pos.x, box.w), y: span(pos.y, box.h) };
  }

  function option(graph, rawPos, selected, narrow, box, active) {
    var c = PCA.ui.colors();
    var pos = fit(rawPos, box);
    var picked = null;
    graph.nodes.forEach(function (n) { if (n.type === "Patient" && n.subjectId === selected) picked = n; });
    var labelMax = narrow ? LABEL_ALL_MAX : LABEL_ALL_MAX_WIDE;
    var nodes = graph.nodes.map(function (n) {
      var drug = n.type === "Drug";
      var chosen = n === picked;
      var near = picked && graph.edges.some(function (e) { return (e.s === picked && e.d === n) || (e.d === picked && e.s === n); });
      var dim = picked && !chosen && !near;
      return {
        id: n.id,
        name: n.id,
        label: n.label,
        type: n.type,
        subjectId: n.subjectId,
        category: drug ? 0 : 1,
        x: pos.x[n.i],
        y: pos.y[n.i],
        symbol: drug ? "roundRect" : "circle",
        symbolSize: drug ? [30, 18] : chosen ? 16 : 9,
        itemStyle: {
          color: drug ? c.orange : c.primary,
          borderColor: chosen ? c.text : c.bg,
          borderWidth: chosen ? 3 : 1,
          opacity: dim ? 0.4 : 1
        },
        label: {
          show: drug || chosen || n.id === active || graph.nodes.length <= labelMax,
          // A patient in the right half is labelled on its left, so the label never runs past
          // the graph's edge.
          position: drug ? "bottom" : pos.x[n.i] > box.w / 2 ? "left" : "right",
          color: c.text,
          // The chart sizes a label by its line height; the browser draws the text 14 px tall.
          // Given the same height, the chart hides every label that would touch another.
          lineHeight: 14,
          fontSize: chosen ? 12 : 11,
          fontWeight: chosen ? 700 : 400,
          formatter: function () { return n.label; }
        }
      };
    });
    var links = graph.edges.map(function (e) {
      var on = picked && (e.s === picked || e.d === picked);
      return {
        source: e.s.id,
        target: e.d.id,
        lineStyle: {
          color: on ? c.primary : c.grey,
          width: on ? 2.5 : 1,
          opacity: picked ? (on ? 1 : 0.2) : 0.45
        }
      };
    });
    return {
      textStyle: { fontFamily: c.font, color: c.text },
      tooltip: { show: false },
      legend: {
        top: 0,
        left: 0,
        itemWidth: 12,
        itemHeight: 12,
        selectedMode: false,
        textStyle: { color: c.textSecondary, fontSize: 12 },
        data: [
          { name: t("legendDrug"), icon: "roundRect" },
          { name: t("legendPatient"), icon: "circle" }
        ]
      },
      series: [{
        type: "graph",
        layout: "none",
        roam: false,
        top: MARGIN.top,
        bottom: MARGIN.bottom,
        left: MARGIN.left,
        right: MARGIN.right,
        categories: [
          { name: t("legendDrug"), itemStyle: { color: c.orange } },
          { name: t("legendPatient"), itemStyle: { color: c.primary } }
        ],
        data: nodes,
        links: links,
        edgeSymbol: ["none", "none"],
        lineStyle: { curveness: 0 },
        emphasis: { disabled: true },
        labelLayout: { hideOverlap: true }
      }]
    };
  }

  function edgeText(e) {
    if (e.relationship === "TAKES" && e.s.type === "Patient") return t("edgeText", { patient: e.s.label, drug: e.d.label });
    return t("edgeOther", { source: e.s.label, relationship: e.relationship, target: e.d.label });
  }

  PCA.Connections = function Connections(props) {
    var narrow = PCA.ui.useMedia(NARROW_QUERY);
    var graph = React.useMemo(function () { return build(props.data); }, [props.data]);
    var pos = React.useMemo(function () { return layout(graph); }, [graph]);
    var height = narrow ? 360 : 400;
    var wrap = React.useRef(null);
    var width = React.useState(0);
    React.useEffect(function () {
      var observer = new ResizeObserver(function () { if (wrap.current) width[1](Math.round(wrap.current.getBoundingClientRect().width)); });
      observer.observe(wrap.current);
      return function () { observer.disconnect(); };
    }, []);
    var box = { w: Math.max(width[0] - MARGIN.left - MARGIN.right, 10), h: height - MARGIN.top - MARGIN.bottom };
    var active = React.useState(null);
    var opt = React.useMemo(function () {
      return option(graph, pos, props.selected, narrow, box, active[0]);
    }, [graph, pos, props.selected, narrow, props.themeVersion, PCA.locale, box.w, box.h, active[0]]);
    // A transparent button over each patient node: a tab stop with the patient's name, and the
    // place hover and focus are read from. The chart draws the label.
    var fitted = React.useMemo(function () { return fit(pos, box); }, [pos, box.w, box.h]);
    var hits = graph.nodes.filter(function (n) { return n.type === "Patient"; }).map(function (n) {
      return h("button", {
        key: n.id,
        type: "button",
        className: "node-hit",
        "aria-label": n.label,
        "aria-pressed": n.subjectId === props.selected,
        style: { left: MARGIN.left + fitted.x[n.i], top: MARGIN.top + fitted.y[n.i] },
        onMouseEnter: function () { active[1](n.id); },
        onMouseLeave: function () { active[1](function (a) { return a === n.id ? null : a; }); },
        onFocus: function () { active[1](n.id); },
        onBlur: function () { active[1](function (a) { return a === n.id ? null : a; }); },
        onClick: function () { props.onSelect(n.subjectId); }
      });
    });
    function click(params) {
      if (params.dataType === "node" && params.data && params.data.type === "Patient") props.onSelect(params.data.subjectId);
    }
    var drawn = graph.nodes.length;
    var foot = graph.total > drawn
      ? t("connPart", { a: u.number(drawn), b: u.number(graph.total) })
      : t("connAll", { n: u.number(graph.total || drawn), e: u.number(typeof props.data.total === "number" ? props.data.total : graph.edges.length) });
    var listed = graph.edges.slice(0, ALT_EDGES);
    return h("div", { className: "connections" },
      h("p", { className: "hint" }, t("connHint")),
      h("div", { ref: wrap, className: "graph-wrap" },
        h(PCA.ui.Chart, { option: opt, label: t("graphLabel"), height: height, className: "chart-graph", onClick: click }),
        h("div", { className: "chart-graph-nodes" }, hits)),
      h("p", { className: "foot", "data-part": "connections-foot" }, foot),
      h("ul", { className: "vh", "aria-label": t("graphLabel") },
        listed.map(function (e, i) { return h("li", { key: i }, edgeText(e)); }),
        graph.edges.length > ALT_EDGES
          ? h("li", { key: "more" }, t("edgesMore", { n: u.number((typeof props.data.total === "number" ? props.data.total : graph.edges.length) - ALT_EDGES) }))
          : null)
    );
  };
})();
