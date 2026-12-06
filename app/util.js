// Formatting, parsing and the arithmetic of text spans. Nothing here counts or groups rows for a
// number the app shows: a number is a cell of a kept table, formatted for the locale.
window.PCA = window.PCA || {};
(function () {
  var loc = PCA.locale;
  var numberFormat = new Intl.NumberFormat(loc);
  var dateFormat = new Intl.DateTimeFormat(loc, { dateStyle: "medium", timeZone: "UTC" });
  var monthFormat = new Intl.DateTimeFormat(loc, { month: "short", year: "numeric", timeZone: "UTC" });
  var percentFormat = new Intl.NumberFormat(loc, { style: "percent", maximumFractionDigits: 1 });

  // A cell as text. A cell longer than 16 KiB arrives as { cut: true, text }.
  function cellText(cell) {
    if (cell === null || cell === undefined) return "";
    if (typeof cell === "object" && !Array.isArray(cell) && typeof cell.text === "string") return cell.text;
    if (Array.isArray(cell)) return cell.map(cellText).join(", ");
    return String(cell);
  }
  function isCut(cell) {
    return !!cell && typeof cell === "object" && !Array.isArray(cell) && cell.cut === true;
  }
  function toNumber(cell) {
    var n = typeof cell === "number" ? cell : Number(cellText(cell));
    return isFinite(n) ? n : 0;
  }
  function isoDay(cell) {
    return cellText(cell).slice(0, 10);
  }

  PCA.util = {
    cellText: cellText,
    isCut: isCut,
    toNumber: toNumber,
    isoDay: isoDay,
    number: function (n) {
      return numberFormat.format(toNumber(n));
    },
    date: function (cell) {
      var day = isoDay(cell);
      var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(day);
      if (!m) return cellText(cell);
      return dateFormat.format(new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])));
    },
    month: function (value) {
      var m = /^(\d{4})-(\d{2})$/.exec(value);
      return m ? monthFormat.format(new Date(Date.UTC(+m[1], +m[2] - 1, 1))) : value;
    },
    // A share of two counts the page shows; formatting, not counting. Never reads 100 % unless
    // the two are equal.
    share: function (part, whole) {
      if (!(whole > 0)) return null;
      var ratio = part / whole;
      if (part < whole && ratio > 0.9995) ratio = 0.999;
      return percentFormat.format(ratio);
    },
    // The terms of a comma-separated list, trimmed, an empty item ignored.
    terms: function (text) {
      return cellText(text)
        .split(",")
        .map(function (s) { return s.trim(); })
        .filter(function (s) { return s !== ""; });
    },
    bytes: function (text) {
      return new TextEncoder().encode(text).length;
    },
    sameTerm: function (a, b) {
      return a.toLowerCase() === b.toLowerCase();
    },
    // The marks of a note: `spans` are { start, end, kind: "drug" | "strength", n } in characters.
    // They are clamped to the text; a span with no part inside the text, or an empty or null one,
    // marks nothing; when the text is cut, a span that reaches past the cut marks nothing at all.
    // Returns consecutive pieces { text, drug, strengths: [n of each strength covering it],
    // ends: [n of each strength that ends here] } that together hold the whole text.
    pieces: function (text, spans, cut) {
      var chars = Array.from(text);
      var size = chars.length;
      var marks = [];
      spans.forEach(function (span) {
        if (typeof span.start !== "number" || typeof span.end !== "number") return;
        if (cut && span.end > size) return;
        var start = Math.max(0, Math.floor(span.start));
        var end = Math.min(size, Math.floor(span.end));
        if (start < end) marks.push({ start: start, end: end, kind: span.kind, n: span.n });
      });
      var points = [0, size];
      marks.forEach(function (m) { points.push(m.start, m.end); });
      points = points
        .filter(function (p, i) { return points.indexOf(p) === i; })
        .sort(function (a, b) { return a - b; });
      var out = [];
      for (var i = 0; i + 1 < points.length; i++) {
        var a = points[i];
        var b = points[i + 1];
        var inside = marks.filter(function (m) { return m.start <= a && m.end >= b; });
        out.push({
          text: chars.slice(a, b).join(""),
          drug: inside.some(function (m) { return m.kind === "drug"; }),
          strengths: inside.filter(function (m) { return m.kind === "strength"; }).map(function (m) { return m.n; }),
          ends: marks.filter(function (m) { return m.kind === "strength" && m.end === b; }).map(function (m) { return m.n; })
        });
      }
      return out;
    }
  };
})();
