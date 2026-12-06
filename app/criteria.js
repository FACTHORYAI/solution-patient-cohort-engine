// Section 1: the criteria of the run on show, and a form to start another run with new ones.
(function () {
  var h = PCA.ui.h;
  var t = PCA.t;
  var u = PCA.util;
  var LIMITS = PCA.LIMITS;
  var SHOWN_TERMS = 4;
  var FIELD_NAMES = { primary_drug: "primaryDrug", interacting_terms: "interactingDrugs" };

  function fieldName(param) {
    return FIELD_NAMES[param] ? t(FIELD_NAMES[param]) : String(param || "");
  }

  // What a field's value breaks, in words, or null.
  function problem(name, value) {
    var limit = LIMITS[name];
    if (limit.nonempty && value.trim() === "") return t("fieldEmpty");
    if (u.bytes(value) > limit.max) return t("fieldTooLong", { max: u.number(limit.max) });
    return null;
  }

  // How the edited terms differ from the shown ones (a term is the same ignoring case).
  function difference(shown, primary, terms) {
    var old = u.terms(shown.interacting_terms || "");
    function has(list, term) { return list.some(function (x) { return u.sameTerm(x, term); }); }
    var parts = [];
    var was = u.cellText(shown.primary_drug).trim();
    if (!u.sameTerm(primary.trim(), was) && primary.trim() !== "") parts.push(t("changePrimary", { from: was, to: primary.trim() }));
    var added = terms.filter(function (x) { return !has(old, x); });
    var removed = old.filter(function (x) { return !has(terms, x); });
    if (added.length) parts.push(t("changeAdded", { list: added.join(", ") }));
    if (removed.length) parts.push(t("changeRemoved", { list: removed.join(", ") }));
    return parts;
  }

  function Chips(props) {
    var criteria = props.criteria;
    var open = React.useState(false);
    var terms = u.terms(criteria.interacting_terms || "");
    var visible = open[0] ? terms : terms.slice(0, SHOWN_TERMS);
    var rest = terms.length - SHOWN_TERMS;
    return h("ul", { className: "chips", "aria-label": t("criteria") },
      h("li", { className: "chip chip-query" }, t("queryLabel") + ": " + t("queryTitle")),
      h("li", { className: "chip" }, t("primaryChip") + ": " + u.cellText(criteria.primary_drug)),
      h("li", { className: "chip chip-group" },
        h("span", { className: "chip-label" }, t("interactingChip") + ":"),
        visible.map(function (term, i) { return h("span", { className: "chip chip-term", key: i + term }, term); }),
        rest > 0
          ? h("button", { type: "button", className: "chip chip-more", "aria-expanded": open[0] ? "true" : "false", onClick: function () { open[1](!open[0]); } },
              open[0] ? t("fewerTerms") : t("moreTerms", { n: u.number(rest) }))
          : null));
  }

  function Editor(props) {
    var shown = props.criteria;
    var primary = React.useState(u.cellText(shown.primary_drug));
    var terms = React.useState(u.terms(shown.interacting_terms || ""));
    var draft = React.useState("");
    var starting = React.useState(false);
    var failure = React.useState(null);
    var inputRef = React.useRef(null);

    // The pending text counts as a term when the form is sent or the field is left.
    function commit(text) {
      var parts = text.split(",").map(function (s) { return s.trim(); }).filter(function (s) { return s !== ""; });
      var list = terms[0].slice();
      parts.forEach(function (p) {
        if (!list.some(function (x) { return u.sameTerm(x, p); })) list.push(p);
      });
      terms[1](list);
      draft[1]("");
      return list;
    }
    function onKey(e) {
      if (e.key === "Enter" || e.key === ",") {
        e.preventDefault();
        commit(draft[0]);
      }
    }
    function remove(i) {
      terms[1](terms[0].filter(function (_x, j) { return j !== i; }));
      if (inputRef.current) inputRef.current.focus();
    }
    var all = terms[0].concat(
      draft[0].split(",").map(function (s) { return s.trim(); }).filter(function (s) {
        return s !== "" && !terms[0].some(function (x) { return u.sameTerm(x, s); });
      })
    );
    var joined = all.join(",");
    var primaryProblem = problem("primary_drug", primary[0]);
    var termsProblem = problem("interacting_terms", joined);
    var changes = difference(shown, primary[0], all);
    var valid = !primaryProblem && !termsProblem;
    var canRun = valid && changes.length > 0 && !starting[0];

    function run() {
      var list = commit(draft[0]);
      starting[1](true);
      failure[1](null);
      PCA.host.startRun({ primary_drug: primary[0].trim(), interacting_terms: list.join(",") }).then(
        function () { starting[1](false); props.onStarted(); },
        function (e) { starting[1](false); failure[1](e); }
      );
    }

    var message = null;
    if (failure[0]) {
      var code = failure[0].error;
      message = code === "too_fast" ? t("runTooFast")
        : code === "no_access" ? t("runNoAccess")
        : code === "invalid" ? t("runInvalid", { field: fieldName(failure[0].param) })
        : t("runUnknown");
    }

    return h("form", { className: "editor", onSubmit: function (e) { e.preventDefault(); } },
      h("div", { className: "field" },
        h("label", { htmlFor: "f-primary" }, t("primaryDrug")),
        h("input", {
          id: "f-primary", type: "text", value: primary[0], autoComplete: "off", spellCheck: false,
          "aria-invalid": primaryProblem ? "true" : "false", "aria-describedby": primaryProblem ? "e-primary" : undefined,
          onChange: function (e) { primary[1](e.target.value); }
        }),
        primaryProblem ? h("p", { className: "field-error", id: "e-primary" }, primaryProblem) : null),
      h("div", { className: "field" },
        h("label", { htmlFor: "f-terms" }, t("interactingDrugs")),
        h("div", { className: "term-box" },
          terms[0].map(function (term, i) {
            return h("span", { className: "chip chip-term chip-edit", key: i + term },
              term,
              h("button", { type: "button", className: "chip-x", "aria-label": t("removeTerm", { term: term }), onClick: function () { remove(i); } }, "×"));
          }),
          h("input", {
            id: "f-terms", ref: inputRef, type: "text", value: draft[0], placeholder: t("addDrug"), autoComplete: "off", spellCheck: false,
            className: "term-input", "aria-invalid": termsProblem ? "true" : "false", "aria-describedby": termsProblem ? "e-terms" : undefined,
            onChange: function (e) {
              var v = e.target.value;
              if (v.indexOf(",") >= 0) commit(v); else draft[1](v);
            },
            onKeyDown: onKey,
            onBlur: function () { if (draft[0].trim() !== "") commit(draft[0]); }
          })),
        termsProblem ? h("p", { className: "field-error", id: "e-terms" }, termsProblem) : null),
      h("p", { className: "changes", "aria-live": "polite" },
        h("strong", null, t("changes") + ": "),
        changes.length ? changes.join("; ") : t("noChanges")),
      h("p", { className: "run-note" }, t("runNote")),
      h("div", { className: "buttons" },
        h("button", { type: "button", className: "btn", onClick: props.onCancel }, t("cancel")),
        h("button", { type: "button", className: "btn btn-primary", disabled: !canRun, "aria-busy": starting[0] ? "true" : undefined, onClick: run }, t("run"))),
      message ? h("p", { className: "run-error", role: "alert" }, message) : null);
  }

  PCA.Criteria = function Criteria(props) {
    var editing = React.useState(false);
    var started = React.useState(false);
    var run = props.run;
    React.useEffect(function () { started[1](false); }, [props.ranAt]);
    if (!run) return null;
    var criteria = run.criteria || {};
    return h("div", { className: "criteria" },
      editing[0]
        ? h(Editor, { criteria: criteria, onCancel: function () { editing[1](false); },
            onStarted: function () { editing[1](false); started[1](true); } })
        : h(React.Fragment, null,
            h("div", { className: "criteria-row" },
              h(Chips, { criteria: criteria }),
              run.canRun
                ? h("button", { type: "button", className: "btn btn-ghost", onClick: function () { editing[1](true); } }, t("editCriteria"))
                : null),
            started[0] ? h("p", { className: "run-started", role: "status" }, t("runStarted")) : null));
  };
})();
