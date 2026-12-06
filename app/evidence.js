// Section 5: evidence. The note behind the selected patient, with the supporting spans marked.
(function () {
  var h = PCA.ui.h;
  var t = PCA.t;
  var u = PCA.util;

  // evidence rows: subject_id, note_id, event_date, fact, kind, start, end, text
  function columns(data) {
    var index = {};
    data.columns.forEach(function (c, i) { index[c.name] = i; });
    return index;
  }

  // The facts of each note, in the order of the rows; a note keeps the text it carries.
  function group(data) {
    var ix = columns(data);
    var notes = [];
    var byId = {};
    data.rows.forEach(function (row) {
      var id = u.cellText(row[ix.note_id]);
      if (!byId[id]) {
        var cell = row[ix.text];
        byId[id] = {
          id: id,
          date: row[ix.event_date],
          text: cell === null || cell === undefined ? null : u.cellText(cell),
          cut: u.isCut(cell),
          facts: []
        };
        notes.push(byId[id]);
      }
      var start = row[ix.start];
      var end = row[ix.end];
      var kind = u.cellText(row[ix.kind]);
      byId[id].facts.push({
        fact: u.cellText(row[ix.fact]),
        kind: kind,
        strength: /_strength$/.test(kind),
        start: typeof start === "number" ? start : null,
        end: typeof end === "number" ? end : null
      });
    });
    return notes;
  }

  function NoteText(props) {
    var note = props.note;
    var spans = note.facts.map(function (f, i) {
      return { start: f.start, end: f.end, kind: f.strength ? "strength" : "drug", n: i + 1 };
    });
    var pieces = u.pieces(note.text, spans, note.cut);
    var children = [];
    pieces.forEach(function (p, i) {
      var inner = p.text;
      if (p.strengths.length) inner = h("mark", { className: "strength" }, inner);
      if (p.drug) inner = h("mark", { className: "drug" }, inner);
      children.push(h(React.Fragment, { key: i }, inner));
      p.ends.forEach(function (n) {
        children.push(h("sup", { key: i + "s" + n, className: "fact-no" }, n));
      });
    });
    return h("p", { className: "note-text" }, children);
  }

  function Note(props) {
    var note = props.note;
    return h("article", { className: "note" },
      h("header", { className: "note-head" },
        h("h3", { className: "note-id" }, t("noteId", { id: note.id })),
        h("span", { className: "note-date" }, u.date(note.date))),
      note.text === null
        ? h("p", { className: "note-missing" }, t("noText"))
        : h(NoteText, { note: note }),
      note.cut ? h("p", { className: "note-missing" }, t("textCut")) : null,
      h("ol", { className: "facts", "aria-label": t("facts") },
        note.facts.map(function (f, i) {
          return h("li", { key: i, className: "fact" },
            h("span", { className: "fact-text" }, f.fact),
            f.start !== null && f.end !== null
              ? h("span", { className: "fact-range" }, " · " + t("characters", { a: u.number(f.start), b: u.number(f.end) }))
              : null);
        })));
  }

  PCA.Evidence = function Evidence(props) {
    var notes = React.useMemo(function () { return group(props.data); }, [props.data]);
    return h("div", { className: "evidence" },
      h("p", { className: "evidence-patient" }, t("evidencePatient") + ": ", h("strong", null, props.subject)),
      h("ul", { className: "key", "aria-label": t("keyNote") },
        h("li", null, h("mark", { className: "drug" }, t("keyDrug"))),
        h("li", null, h("mark", { className: "strength" }, t("keyStrength")), h("sup", { className: "fact-no" }, "n"))),
      h("p", { className: "key-note" }, t("keyNote")),
      notes.length === 0 ? h("p", { className: "note-missing" }, t("noEvidence")) : notes.map(function (n) { return h(Note, { key: n.id, note: n }); }));
  };
})();
