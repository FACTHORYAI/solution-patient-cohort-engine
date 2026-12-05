// Shared pieces: the quiet box for loading, error and empty, a section, the chart wrapper and
// the colours read from the frame's theme.
window.PCA = window.PCA || {};
(function () {
  var h = React.createElement;
  var t = PCA.t;

  // The colours of the frame's theme, read from the computed properties of <html>.
  function colors() {
    var style = getComputedStyle(document.documentElement);
    function v(name, fallback) {
      var value = style.getPropertyValue(name);
      return value && value.trim() ? value.trim() : fallback;
    }
    return {
      bg: v("--fh-bg", "#ffffff"),
      bgSecondary: v("--fh-bg-secondary", "#f5f6f8"),
      border: v("--fh-border", "#d9dce1"),
      divider: v("--fh-divider", "#e8eaee"),
      text: v("--fh-text", "#1a1d23"),
      textSecondary: v("--fh-text-secondary", "#5b6270"),
      primary: v("--fh-primary", "#2563eb"),
      blue: v("--fh-blue", "#2f6fed"),
      green: v("--fh-green", "#1a7f4b"),
      grey: v("--fh-grey", "#6b7280"),
      orange: v("--fh-orange", "#c2570c"),
      yellow: v("--fh-yellow", "#a16207"),
      red: v("--fh-red", "#c62828"),
      font: v("--fh-font", "system-ui, sans-serif")
    };
  }

  function useMedia(query) {
    var state = React.useState(function () { return window.matchMedia(query).matches; });
    React.useEffect(function () {
      var list = window.matchMedia(query);
      function on() { state[1](list.matches); }
      on();
      list.addEventListener("change", on);
      return function () { list.removeEventListener("change", on); };
    }, [query]);
    return state[0];
  }

  // A quiet box: loading, error or empty. `height` is the height of the part it stands in for.
  function Quiet(props) {
    return h(
      "div",
      {
        className: "quiet" + (props.kind ? " quiet-" + props.kind : ""),
        style: props.height ? { minHeight: props.height } : undefined,
        role: props.kind === "error" ? "status" : undefined
      },
      props.children
    );
  }

  function LoadingBox(props) {
    return h(Quiet, { kind: "loading", height: props.height }, h("p", { className: "quiet-text" }, t("loading")));
  }

  // The words for an error code, and the button when one is wanted.
  function ErrorBox(props) {
    var state = props.state || {};
    var code = state.code;
    var text;
    if (code === "no_access") text = t("errNoAccess", { table: state.table || props.table });
    else if (code === "no_run") text = t("errNoRun");
    else if (code === "too_many" || code === "too_fast") text = t("errTooMany");
    else text = t("errUnknown");
    var button = code === "unknown" || ((code === "too_many" || code === "too_fast") && state.exhausted);
    return h(
      Quiet,
      { kind: "error", height: props.height },
      h("p", { className: "quiet-text" }, text),
      button && props.onRetry
        ? h("button", { type: "button", className: "btn", onClick: props.onRetry }, t("tryAgain"))
        : null
    );
  }

  // What a part shows when its table is not there yet: nothing, the loading box or the error.
  function pending(state, table, height, onRetry) {
    if (!state || state.status === "loading") return h(LoadingBox, { height: height });
    if (state.status === "error") return h(ErrorBox, { state: state, table: table, height: height, onRetry: onRetry });
    return null;
  }

  function Section(props) {
    var id = "h-" + props.id;
    return h(
      "section",
      { className: "section " + (props.className || ""), "aria-labelledby": id, id: "s-" + props.id },
      h(
        "div",
        { className: "section-head" },
        h("h2", { id: id }, props.title),
        props.aside || null
      ),
      props.children
    );
  }

  // An ECharts chart drawn as SVG, so its text is real text. `option` is replaced whole; the
  // chart follows the size of its box.
  function Chart(props) {
    var ref = React.useRef(null);
    var chart = React.useRef(null);
    var onClick = React.useRef(props.onClick);
    onClick.current = props.onClick;
    React.useEffect(function () {
      var el = ref.current;
      var c = echarts.init(el, null, { renderer: "svg" });
      chart.current = c;
      c.on("click", function (params) {
        if (onClick.current) onClick.current(params);
      });
      var observer = new ResizeObserver(function () { c.resize(); });
      observer.observe(el);
      return function () {
        observer.disconnect();
        c.dispose();
        chart.current = null;
      };
    }, []);
    React.useEffect(function () {
      if (chart.current) {
        chart.current.setOption(Object.assign({ animation: false }, props.option), true);
        chart.current.resize();
      }
    }, [props.option]);
    return h("div", {
      ref: ref,
      className: "chart " + (props.className || ""),
      role: "img",
      "aria-label": props.label,
      style: { height: props.height }
    });
  }

  PCA.ui = {
    h: h,
    colors: colors,
    useMedia: useMedia,
    Quiet: Quiet,
    LoadingBox: LoadingBox,
    ErrorBox: ErrorBox,
    pending: pending,
    Section: Section,
    Chart: Chart
  };
})();
