// The limits of the two criteria, one small table. They are the declarations of the question's
// query in facthory.toml (the page gives the app only the criteria's values); a test compares
// this table with the manifest. `max` is in bytes of UTF-8.
window.PCA = window.PCA || {};
PCA.LIMITS = {
  "primary_drug": { "max": 128, "nonempty": true },
  "interacting_terms": { "max": 1024, "nonempty": true }
};
