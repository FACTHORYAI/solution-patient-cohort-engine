-- Where the notes say it: for each cohort patient, the facts that put them in the cohort, one
-- row per supporting span of a note. A fact is a use of a drug found along the graph's
-- medication path Patient -RXNORM_CODE-> RxNorm -DRUG_GENERIC-> Drug in one note, or a
-- STRENGTH edge of that drug in the same note. The drug is named by its node id, 'Drug:' and
-- the name that cohort carries.
--   kind              primary_drug        a note of a cohort row (same patient, date and drug)
--                     interacting_drug    a note, on any date, with a drug in interacting_drugs
--                     primary_drug_strength, interacting_drug_strength
--                                         the strength given for that drug in that note
--   fact              the drug's name; for a strength 'drug: strength text', for example
--                     'warfarin: 3 mg'
--   start, "end"      the character span of the edge in the note, start included and end
--                     excluded, counted from 0, as the edge's evidence columns give it; both
--                     are null when the edge has no span. Such a row is kept, with the text.
--   text              the full text of the note, null when the note is not in notes
-- A drug use that is both the primary and an interacting drug gives a row of each kind.
WITH uses AS (
    SELECT rx.source_id AS patient_id,
           rx.evidence_document_id AS note_id,
           rx.valid_from AS event_date,
           dg.target_id AS drug_id,
           rx.evidence_start AS span_start,
           rx.evidence_end AS span_end
    FROM graph_edges AS rx
    JOIN graph_edges AS dg
        ON dg.source_id = rx.target_id
       AND dg.relationship = 'DRUG_GENERIC'
       AND dg.evidence_document_id = rx.evidence_document_id
    WHERE rx.relationship = 'RXNORM_CODE'
),
roles AS (
    SELECT DISTINCT c.subject_id, u.note_id, u.event_date, u.drug_id, u.span_start, u.span_end,
           'primary_drug' AS kind
    FROM cohort AS c
    JOIN uses AS u
        ON u.patient_id = 'Patient:' || c.subject_id
       AND u.event_date = c.event_date
       AND u.drug_id = 'Drug:' || c.primary_drug

    UNION

    SELECT DISTINCT i.subject_id, u.note_id, u.event_date, u.drug_id, u.span_start, u.span_end,
           'interacting_drug' AS kind
    FROM (SELECT DISTINCT subject_id, unnest(interacting_drugs) AS drug_name FROM cohort) AS i
    JOIN uses AS u
        ON u.patient_id = 'Patient:' || i.subject_id
       AND u.drug_id = 'Drug:' || i.drug_name
),
spans AS (
    SELECT subject_id, note_id, event_date, substr(drug_id, 6) AS fact, kind,
           span_start, span_end
    FROM roles

    UNION

    SELECT r.subject_id, r.note_id, r.event_date,
           substr(r.drug_id, 6) || ': ' || s.value, r.kind || '_strength',
           s.evidence_start, s.evidence_end
    FROM (SELECT DISTINCT subject_id, note_id, event_date, drug_id, kind FROM roles) AS r
    JOIN graph_edges AS s
        ON s.source_id = r.drug_id
       AND s.relationship = 'STRENGTH'
       AND s.evidence_document_id = r.note_id
)
SELECT sp.subject_id,
       sp.note_id,
       sp.event_date,
       sp.fact,
       sp.kind,
       sp.span_start::INTEGER AS start,
       sp.span_end::INTEGER AS "end",
       n.text
FROM spans AS sp
LEFT JOIN notes AS n ON n.note_id = sp.note_id
ORDER BY sp.subject_id, sp.event_date, sp.note_id, sp.span_start NULLS LAST,
         sp.span_end NULLS LAST, sp.kind, sp.fact
