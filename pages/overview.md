# Patient Cohort Engine

This solution finds, in a set of clinical notes, the patients who match a question about their medicines, and shows the words in the note that say so.

## What it answers

Which patients take a drug together with another drug it interacts with? The example is warfarin, a blood thinner, together with an anti-inflammatory painkiller (an NSAID such as ibuprofen or naproxen). You choose the drug and the interacting drugs. The app then shows how many patients are left after each step, who is in the cohort, and, for each patient, the notes that put them there, with the evidence marked in the note.

## What it runs on

It reads clinical notes, each with a patient, a date and the text. The medicines and findings were taken from the notes beforehand, and every one of them knows the note and the place in it where it was found. On the sample data the notes are invented: no real patient is in them.

## Limits

- A match depends on the drug names the notes use, as they were read. A drug written in an unusual way can be missed, and a brand name counts for the drug it stands for only if it was read as that drug.
- The sample is small and its notes are cleaner than real ones. It shows how the answer looks, not how many patients a real record holds.
- The cohort is a list of patients to look at, and a person reads the notes behind it. It is not a diagnosis.
- The results are for research and analysis, not for clinical decisions.
