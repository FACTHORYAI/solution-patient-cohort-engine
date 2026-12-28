# Patient Cohort Engine

This solution finds, in a set of clinical notes, the patients who match a question about their medicines, and shows the words in the note that say so.

## What it answers

Which patients take a drug together with another drug it interacts with? The example is warfarin, a blood thinner, together with an anti-inflammatory painkiller (an NSAID such as ibuprofen or naproxen). You choose the drug and the interacting drugs. The app then shows how many patients are left after each step, who is in the cohort, and, for each patient, the notes that put them there, with the evidence marked in the note.

## What it runs on

It reads clinical notes, each with a patient, a date and the text. The medicines and findings were taken from the notes beforehand, and every one of them knows the note and the place in it where it was found. On the sample data the notes are invented: no real patient is in them.

## Using your own data

The app reads three tables. Load them in the data catalog from a file, or use a source your administrator connected, then choose them under **Data** on the app's page.

- **Notes:** one row per note, with an id of the note and of the patient, the note's text, the patient's sex and date of birth, and the note's date if you have it. They usually come from your hospital information system: discharge letters and progress notes.
- **Medicines:** one row per detail of a medicine a note mentions (the drug as written, and its dose, how often, how it is taken or why), with the note it comes from, the date and a drug code.
- **Findings:** one row per symptom, procedure, condition or test a note mentions, with the note it comes from and the date.

The medicines and findings are read out of the notes by a text-extraction step your organisation runs, or come from coded records that name their note. This app does not read them out of your notes itself. A missing column, or a value that cannot be read, stops the app before it runs, and it says which column. If your columns are named differently, or a date or a number is kept as text, ask the agent to run the app on your tables: it proposes which column is which and how it is written, and you accept that before anything runs.

## Limits

- A match depends on the drug names the notes use, as they were read. A drug written in an unusual way can be missed, and a brand name counts for the drug it stands for only if it was read as that drug.
- The sample is small and its notes are cleaner than real ones. It shows how the answer looks, not how many patients a real record holds.
- The cohort is a list of patients to look at, and a person reads the notes behind it. It is not a diagnosis.
- The results are for research and analysis, not for clinical decisions.
