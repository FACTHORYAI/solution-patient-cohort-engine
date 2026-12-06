// Section 3: who is in it. Three charts from `makeup`, then the table `cohort`.
(function () {
  var h = PCA.ui.h;
  var t = PCA.t;
  var u = PCA.util;
  var BANDS = ["under_18", "18_39", "40_64", "65_79", "80_plus", "unknown"];

  // makeup rows are [dimension, value, patients, series]
  function dimension(rows, name) {
    return rows
      .filter(function (r) { return r[0] === name; })
      .map(function (r) { return { value: String(r[1]), patients: u.toNumber(r[2]), series: r[3] === null ? null : String(r[3]) }; });
  }

  function base(c) {
    return {
      textStyle: { fontFamily: c.font, color: c.text },
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, confine: true }
    };
  }
  function axisStyle(c) {
    return { axisLine: { lineStyle: { color: c.border } }, axisTick: { show: false }, axisLabel: { color: c.textSecondary, fontSize: 11 } };
  }

  function drugsOption(rows) {
    var c = PCA.ui.colors();
    return Object.assign(base(c), {
      grid: { left: 112, right: 40, top: 4, bottom: 4, containLabel: false },
      xAxis: { type: "value", show: false, min: 0 },
      yAxis: Object.assign({ type: "category", inverse: true, data: rows.map(function (r) { return r.value; }) }, axisStyle(c), {
        axisLabel: { color: c.text, fontSize: 12, width: 100, overflow: "truncate" }
      }),
      series: [{
        name: t("seriesPatients"),
        type: "bar",
        data: rows.map(function (r) { return r.patients; }),
        barWidth: 14,
        itemStyle: { color: c.primary, borderRadius: 3 },
        label: { show: true, position: "right", color: c.text, fontSize: 12, formatter: function (p) { return u.number(p.value); } }
      }]
    });
  }

  function monthsOption(rows) {
    var c = PCA.ui.colors();
    var sorted = rows.slice().sort(function (a, b) { return a.value < b.value ? -1 : a.value > b.value ? 1 : 0; });
    return Object.assign(base(c), {
      tooltip: { trigger: "axis", confine: true },
      grid: { left: 4, right: 14, top: 18, bottom: 4, containLabel: true },
      xAxis: Object.assign({ type: "category", boundaryGap: true, data: sorted.map(function (r) { return u.month(r.value); }) }, axisStyle(c), {
        axisLabel: { color: c.textSecondary, fontSize: 11, hideOverlap: true }
      }),
      yAxis: { type: "value", minInterval: 1, min: 0, axisLabel: { color: c.textSecondary, fontSize: 11 }, splitLine: { lineStyle: { color: c.divider } } },
      series: [{
        name: t("seriesPatients"),
        type: "line",
        data: sorted.map(function (r) { return r.patients; }),
        symbolSize: 7,
        lineStyle: { color: c.primary, width: 2 },
        itemStyle: { color: c.primary },
        label: { show: sorted.length <= 12, position: "top", color: c.text, fontSize: 11, formatter: function (p) { return u.number(p.value); } }
      }]
    });
  }

  function genderName(g) {
    var id = "gender." + g;
    return PCA.has(id) ? t(id) : g;
  }
  function bandName(b) {
    var id = "band." + b;
    return PCA.has(id) ? t(id) : b;
  }

  function bandsOption(rows) {
    var c = PCA.ui.colors();
    var present = BANDS.filter(function (b) { return rows.some(function (r) { return r.value === b; }); });
    rows.forEach(function (r) { if (present.indexOf(r.value) < 0) present.push(r.value); });
    var genders = [];
    rows.forEach(function (r) { if (genders.indexOf(r.series) < 0) genders.push(r.series); });
    var order = ["F", "M"];
    genders.sort(function (a, b) {
      function rank(g) { return g === "unknown" ? 99 : order.indexOf(g) >= 0 ? order.indexOf(g) : 50; }
      return rank(a) - rank(b) || (a < b ? -1 : a > b ? 1 : 0);
    });
    var palette = { F: c.primary, M: c.orange, unknown: c.grey };
    var spare = [c.green, c.blue, c.yellow];
    return Object.assign(base(c), {
      legend: { top: 0, right: 0, itemWidth: 10, itemHeight: 10, textStyle: { color: c.textSecondary, fontSize: 11 } },
      grid: { left: 4, right: 4, top: 26, bottom: 4, containLabel: true },
      xAxis: Object.assign({ type: "category", data: present.map(bandName) }, axisStyle(c)),
      yAxis: { type: "value", minInterval: 1, min: 0, axisLabel: { color: c.textSecondary, fontSize: 11 }, splitLine: { lineStyle: { color: c.divider } } },
      series: genders.map(function (g, i) {
        return {
          name: genderName(g),
          type: "bar",
          stack: "gender",
          barMaxWidth: 36,
          labelLayout: { hideOverlap: true },
          itemStyle: { color: palette[g] || spare[i % spare.length] },
          label: {
            show: true,
            position: "inside",
            fontSize: 11,
            color: c.bg,
            formatter: function (p) { return p.value ? u.number(p.value) : ""; }
          },
          data: present.map(function (b) {
            var row = rows.filter(function (r) { return r.value === b && r.series === g; })[0];
            return row ? row.patients : null;
          })
        };
      })
    });
  }

  function summary(rows, name) {
    return rows.map(function (r) { return name(r) + ": " + u.number(r.patients); }).join("; ");
  }

  PCA.Makeup = function Makeup(props) {
    var theme = props.themeVersion;
    var drugs = React.useMemo(function () { return dimension(props.rows, "interacting_drug"); }, [props.rows]);
    var months = React.useMemo(function () { return dimension(props.rows, "first_event_month"); }, [props.rows]);
    var bands = React.useMemo(function () { return dimension(props.rows, "age_band"); }, [props.rows]);
    var o1 = React.useMemo(function () { return drugsOption(drugs); }, [drugs, theme]);
    var o2 = React.useMemo(function () { return monthsOption(months); }, [months, theme, PCA.locale]);
    var o3 = React.useMemo(function () { return bandsOption(bands); }, [bands, theme, PCA.locale]);
    var drugsHeight = Math.max(150, drugs.length * 26 + 16);
    function card(id, title, option, label, height, className) {
      return h("div", { className: "card", key: id },
        h("h3", { className: "card-title" }, title),
        h(PCA.ui.Chart, { option: option, label: title + ". " + label, height: height, className: className }));
    }
    return h("div", { className: "charts" },
      card("drugs", t("chartDrugs"), o1, summary(drugs, function (r) { return r.value; }), drugsHeight, "chart-drugs"),
      card("months", t("chartMonths"), o2, summary(months, function (r) { return u.month(r.value); }), 150, "chart-months"),
      card("bands", t("chartBands"), o3, summary(bands, function (r) { return bandName(r.value) + " (" + genderName(r.series) + ")"; }), 150, "chart-bands")
    );
  };

  // The table `cohort`: the rows it holds, sorted by date, oldest first. A row is a button.
  var COLUMNS = ["subject_id", "event_date", "primary_drug", "interacting_drugs"];

  function sortRows(rows) {
    function text(row, i) { return u.cellText(row[i]); }
    return rows.slice().sort(function (a, b) {
      return (
        (u.isoDay(a[1]) < u.isoDay(b[1]) ? -1 : u.isoDay(a[1]) > u.isoDay(b[1]) ? 1 : 0) ||
        (text(a, 0) < text(b, 0) ? -1 : text(a, 0) > text(b, 0) ? 1 : 0) ||
        (text(a, 2) < text(b, 2) ? -1 : text(a, 2) > text(b, 2) ? 1 : 0)
      );
    });
  }

  PCA.CohortTable = function CohortTable(props) {
    var data = props.data;
    var index = COLUMNS.map(function (name) {
      return data.columns.map(function (c) { return c.name; }).indexOf(name);
    });
    var rows = React.useMemo(function () {
      return sortRows(data.rows.map(function (r) { return index.map(function (i) { return r[i]; }); }));
    }, [data]);
    var shown = rows.length;
    return h("div", { className: "cohort" },
      h("div", { className: "table-meta" },
        h("span", { className: "meta-count" }, t("showing", { a: u.number(shown), b: u.number(data.total) })),
        h("span", { className: "meta-sort" }, t("sortedBy"))),
      h("div", { className: "table-box" + (shown > 12 ? " tall" : ""), tabIndex: 0, role: "region", "aria-label": t("tableLabel") },
        h("table", { role: "grid", className: "cohort-table", "aria-label": t("tableLabel") },
          h("thead", null, h("tr", { role: "row" },
            ["colPatient", "colDate", "colPrimary", "colInteracting"].map(function (key) {
              return h("th", { key: key, role: "columnheader", scope: "col" }, t(key));
            }))),
          h("tbody", null, rows.map(function (r, i) {
            var id = u.cellText(r[0]);
            var selected = props.selected === id;
            return h("tr", { key: i + ":" + id, role: "row", "aria-selected": selected ? "true" : "false", className: selected ? "selected" : "" },
              h("td", { role: "gridcell" },
                h("button", { type: "button", className: "row-btn", onClick: function () { props.onSelect(id); } }, id)),
              h("td", { role: "gridcell" }, u.date(r[1])),
              h("td", { role: "gridcell" }, u.cellText(r[2])),
              h("td", { role: "gridcell" }, u.cellText(r[3])));
          })))),
      data.more ? h("p", { className: "more-note" }, t("moreNote")) : null
    );
  };
})();
