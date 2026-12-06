// Section 2: how the cohort narrows. One bar per row of `narrowing`.
(function () {
  var h = PCA.ui.h;
  var t = PCA.t;
  var u = PCA.util;

  function stepName(key, drug) {
    var id = "step." + key;
    return PCA.has(id) ? t(id, { drug: drug }) : key;
  }

  // The rows in step order, each with the share of the step before (two counts the page shows).
  function steps(rows, drug) {
    return rows
      .slice()
      .sort(function (a, b) { return u.toNumber(a[0]) - u.toNumber(b[0]); })
      .map(function (row, i, all) {
        var patients = u.toNumber(row[2]);
        var before = i > 0 ? u.toNumber(all[i - 1][2]) : null;
        var share = before === null ? null : u.share(patients, before);
        return {
          key: String(row[1]),
          name: stepName(String(row[1]), drug),
          patients: patients,
          text: u.number(patients),
          share: share === null ? "" : t("ofPrevious", { x: share })
        };
      });
  }

  function option(list, narrow) {
    var c = PCA.ui.colors();
    var biggest = list.reduce(function (m, s) { return Math.max(m, s.patients); }, 1);
    return {
      textStyle: { fontFamily: c.font, color: c.text },
      grid: { left: 4, right: 4, top: 4, bottom: 4, containLabel: true },
      xAxis: { type: "value", show: false, min: 0, max: biggest / (narrow ? 0.34 : 0.55) },
      yAxis: {
        type: "category",
        inverse: true,
        data: list.map(function (s) { return s.name; }),
        axisTick: { show: false },
        axisLine: { lineStyle: { color: c.border } },
        axisLabel: {
          color: c.text,
          fontSize: 12,
          lineHeight: 15,
          width: narrow ? 126 : 220,
          overflow: "break",
          margin: 10
        }
      },
      series: [
        {
          type: "bar",
          data: list.map(function (s) { return s.patients; }),
          barWidth: narrow ? 16 : 18,
          itemStyle: { color: c.primary, borderRadius: 3 },
          label: {
            show: true,
            position: "right",
            color: c.text,
            fontSize: 12,
            lineHeight: 15,
            formatter: function (p) {
              var s = list[p.dataIndex];
              return s.share ? "{n|" + s.text + "}\n{s|" + s.share + "}" : "{n|" + s.text + "}";
            },
            rich: {
              n: { fontWeight: 600, fontSize: 13, color: c.text, lineHeight: 16 },
              s: { fontSize: 11, color: c.textSecondary, lineHeight: 14 }
            }
          }
        }
      ]
    };
  }

  PCA.Narrowing = function Narrowing(props) {
    var narrow = PCA.ui.useMedia("(max-width: 767px)");
    var list = React.useMemo(function () { return steps(props.rows, props.drug); }, [props.rows, props.drug, PCA.locale]);
    var opt = React.useMemo(function () { return option(list, narrow); }, [list, narrow, props.themeVersion]);
    var label = list.map(function (s) { return s.name + ": " + s.text + (s.share ? " (" + s.share + ")" : ""); }).join("; ");
    return h(PCA.ui.Chart, { option: opt, label: label, height: narrow ? 176 : 132, className: "chart-narrowing" });
  };
})();
