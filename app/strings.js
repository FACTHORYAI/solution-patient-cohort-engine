// Every string the app shows, in English and German, in one place. A test fails when a key
// lacks either language. {name} marks a value that is filled in.
window.PCA = window.PCA || {};
(function () {
  var S = {
    appName: { en: "Patient cohort app", de: "App Patientenkohorte" },
    appTitle: { en: "Patient cohort", de: "Patientenkohorte" },

    // states
    loading: { en: "Loading", de: "Wird geladen" },
    tryAgain: { en: "Try again", de: "Erneut versuchen" },
    errNoAccess: { en: "You do not have access to this part.", de: "Sie haben keinen Zugriff auf diesen Teil." },
    errNoRun: { en: "This app has no result yet.", de: "Diese App hat noch kein Ergebnis." },
    errTooMany: {
      en: "Too many requests. This part loads again shortly.",
      de: "Zu viele Anfragen. Dieser Teil wird in Kürze erneut geladen."
    },
    errUnknown: { en: "This part could not be loaded.", de: "Dieser Teil konnte nicht geladen werden." },
    emptyCohort: { en: "No patient matches these criteria.", de: "Kein Patient erfüllt diese Kriterien." },

    // 1 criteria
    criteria: { en: "Criteria", de: "Kriterien" },
    editCriteria: { en: "Edit criteria", de: "Kriterien bearbeiten" },
    queryLabel: { en: "Query", de: "Abfrage" },
    queryTitle: {
      en: "Patients on a drug together with an interacting drug",
      de: "Patienten mit einem Arzneimittel zusammen mit einem wechselwirkenden Arzneimittel"
    },
    primaryDrug: { en: "Primary drug", de: "Hauptarzneimittel" },
    primaryChip: { en: "primary drug", de: "Hauptarzneimittel" },
    interactingChip: { en: "interacting", de: "wechselwirkend" },
    interactingDrugs: { en: "Interacting drugs", de: "Wechselwirkende Arzneimittel" },
    moreTerms: { en: "+{n} more", de: "+{n} weitere" },
    fewerTerms: { en: "Show fewer", de: "Weniger anzeigen" },
    addDrug: { en: "Add a drug (Enter)", de: "Arzneimittel hinzufügen (Enter)" },
    removeTerm: { en: "Remove {term}", de: "{term} entfernen" },
    changes: { en: "Changes", de: "Änderungen" },
    noChanges: { en: "none yet", de: "noch keine" },
    changePrimary: { en: "primary drug {from} → {to}", de: "Hauptarzneimittel {from} → {to}" },
    changeAdded: { en: "added {list}", de: "hinzugefügt: {list}" },
    changeRemoved: { en: "removed {list}", de: "entfernt: {list}" },
    runNote: {
      en: "Running writes a new version of the result. The one you see stays until it is ready.",
      de: "Das Ausführen schreibt eine neue Version des Ergebnisses. Die angezeigte bleibt, bis die neue fertig ist."
    },
    cancel: { en: "Cancel", de: "Abbrechen" },
    run: { en: "Run", de: "Ausführen" },
    runStarted: {
      en: "A new run has started. This page shows it when it is ready.",
      de: "Eine neue Ausführung wurde gestartet. Diese Seite zeigt sie, sobald sie fertig ist."
    },
    runTooFast: {
      en: "This app was run too often in the last hour. Try again later.",
      de: "Diese App wurde in der letzten Stunde zu oft ausgeführt. Versuchen Sie es später erneut."
    },
    runNoAccess: {
      en: "You do not have access to everything this needs.",
      de: "Sie haben keinen Zugriff auf alles, was dafür nötig ist."
    },
    runInvalid: { en: "The value of “{field}” is not accepted.", de: "Der Wert von „{field}“ wird nicht akzeptiert." },
    runUnknown: { en: "The run could not be started.", de: "Die Ausführung konnte nicht gestartet werden." },
    fieldEmpty: { en: "This field must not be empty.", de: "Dieses Feld darf nicht leer sein." },
    fieldTooLong: { en: "This is longer than the {max} bytes allowed.", de: "Das ist länger als die erlaubten {max} Bytes." },

    // 2 narrowing
    narrows: { en: "How the cohort narrows", de: "So wird die Kohorte enger" },
    narrowsIntro: {
      en: "From all patients with notes down to the cohort. Every step shows its count and its share of the step before.",
      de: "Von allen Patienten mit Notizen bis zur Kohorte. Jeder Schritt zeigt seine Anzahl und seinen Anteil am Schritt davor."
    },
    "step.all_patients": { en: "All patients with notes", de: "Alle Patienten mit Notizen" },
    "step.on_primary_drug": { en: "Patients on {drug}", de: "Patienten mit {drug}" },
    "step.with_interacting_drug": { en: "With an interacting drug", de: "Mit wechselwirkendem Arzneimittel" },
    ofPrevious: { en: "{x} of the step before", de: "{x} des vorigen Schritts" },

    // 3 who
    who: { en: "Who is in it", de: "Wer gehört dazu" },
    whoNote: {
      en: "A patient taking more than one interacting drug counts under each of them.",
      de: "Ein Patient mit mehr als einem wechselwirkenden Arzneimittel wird bei jedem davon gezählt."
    },
    chartDrugs: { en: "Patients by interacting drug", de: "Patienten nach wechselwirkendem Arzneimittel" },
    chartMonths: { en: "Patients by month of first event", de: "Patienten nach Monat des ersten Ereignisses" },
    chartBands: { en: "Patients by age band and gender", de: "Patienten nach Altersgruppe und Geschlecht" },
    seriesPatients: { en: "Patients", de: "Patienten" },
    "band.under_18": { en: "under 18", de: "unter 18" },
    "band.18_39": { en: "18–39", de: "18–39" },
    "band.40_64": { en: "40–64", de: "40–64" },
    "band.65_79": { en: "65–79", de: "65–79" },
    "band.80_plus": { en: "80 and over", de: "80 und älter" },
    "band.unknown": { en: "unknown", de: "unbekannt" },
    "gender.F": { en: "Female", de: "Weiblich" },
    "gender.M": { en: "Male", de: "Männlich" },
    "gender.unknown": { en: "Gender unknown", de: "Geschlecht unbekannt" },
    tableLabel: { en: "Patients in the cohort", de: "Patienten der Kohorte" },
    colPatient: { en: "Patient ID", de: "Patienten-ID" },
    colDate: { en: "Date", de: "Datum" },
    colPrimary: { en: "Primary drug", de: "Hauptarzneimittel" },
    colInteracting: { en: "Interacting drugs", de: "Wechselwirkende Arzneimittel" },
    showing: { en: "Showing {a} of {b}", de: "{a} von {b} angezeigt" },
    sortedBy: { en: "Sorted by date, oldest first", de: "Sortiert nach Datum, älteste zuerst" },
    moreNote: {
      en: "The first 500 by date. The whole result stays in the table cohort; narrow the criteria or ask about this to get at the rest.",
      de: "Die ersten 500 nach Datum. Das ganze Ergebnis bleibt in der Tabelle cohort; Kriterien eingrenzen oder dazu fragen, um an den Rest zu kommen."
    },

    // 4 connections
    connections: { en: "Connections", de: "Verbindungen" },
    connIntro: { en: "Patients and the drugs they take.", de: "Patienten und die Arzneimittel, die sie nehmen." },
    openInvestigation: { en: "Open as an investigation", de: "Als Untersuchung öffnen" },
    connAll: { en: "{n} nodes, {e} connections, all shown", de: "{n} Knoten, {e} Verbindungen, alle angezeigt" },
    connPart: { en: "{a} of {b} shown, by number of connections", de: "{a} von {b} angezeigt, nach Anzahl der Verbindungen" },
    connHint: {
      en: "Select a patient to highlight their connections.",
      de: "Wählen Sie einen Patienten, um seine Verbindungen hervorzuheben."
    },
    legendDrug: { en: "Drug", de: "Arzneimittel" },
    legendPatient: { en: "Patient", de: "Patient" },
    graphLabel: { en: "Graph of patients and the drugs they take", de: "Graph der Patienten und der Arzneimittel, die sie nehmen" },
    edgeText: { en: "{patient} takes {drug}", de: "{patient} nimmt {drug}" },
    edgeOther: { en: "{source} {relationship} {target}", de: "{source} {relationship} {target}" },
    edgesMore: { en: "and {n} more", de: "und {n} weitere" },

    // 5 evidence
    evidence: { en: "Evidence", de: "Belege" },
    noPatientTitle: { en: "No patient selected", de: "Kein Patient gewählt" },
    noPatientText: {
      en: "Select a patient in the table or the graph to read the note behind them.",
      de: "Wählen Sie einen Patienten in der Tabelle oder im Graphen, um die Notiz dahinter zu lesen."
    },
    evidencePatient: { en: "Patient ID", de: "Patienten-ID" },
    keyDrug: { en: "Drug mention", de: "Arzneimittel" },
    keyStrength: { en: "Strength", de: "Dosierung" },
    keyNote: { en: "Only the passages that support a fact are marked.", de: "Nur Textstellen, die eine Aussage stützen, sind markiert." },
    noteId: { en: "Note {id}", de: "Notiz {id}" },
    facts: { en: "Facts", de: "Aussagen" },
    characters: { en: "characters {a} to {b}", de: "Zeichen {a} bis {b}" },
    noText: { en: "The text of this note is not available.", de: "Der Text dieser Notiz ist nicht verfügbar." },
    textCut: { en: "The text of this note is shown cut.", de: "Der Text dieser Notiz wird gekürzt angezeigt." },
    noEvidence: { en: "There are no facts for this patient.", de: "Für diesen Patienten gibt es keine Aussagen." },

    // footer
    footer: {
      en: "Results are for research and analytics, not clinical decisions.",
      de: "Die Ergebnisse dienen Forschung und Analyse, nicht klinischen Entscheidungen."
    }
  };

  PCA.STRINGS = S;
  PCA.locale = window.facthory && window.facthory.locale === "de" ? "de" : "en";

  // The text for a key in the viewer's language, with {name} values filled in. A key with no
  // entry is shown as itself, so a gap is visible and a test can find it.
  PCA.t = function (key, values) {
    var entry = S[key];
    var text = entry ? entry[PCA.locale] : key;
    if (values) {
      text = text.replace(/\{(\w+)\}/g, function (all, name) {
        return Object.prototype.hasOwnProperty.call(values, name) ? String(values[name]) : all;
      });
    }
    return text;
  };
  PCA.has = function (key) {
    return Object.prototype.hasOwnProperty.call(S, key);
  };
})();
