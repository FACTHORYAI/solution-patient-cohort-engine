-- How the cohort of cohort_drug_interaction narrows, one row per condition it applies, in
-- the order it applies them. Each row is the number of distinct patients left after that
-- condition. $primary_drug and $interacting_terms are the criteria of that query and mean the
-- same here: a drug matches when its name contains the term, ignoring case; the terms are a
-- comma-separated list.
--   1 all_patients            every Patient node in the graph
--   2 on_primary_drug         patients with a drug whose name contains $primary_drug
--   3 with_interacting_drug   of those, patients who also have a drug that contains one of
--                             $interacting_terms (the primary drug itself may be that drug)
-- The last row is the number of distinct patients cohort_drug_interaction returns.
WITH drug_use AS (
    SELECT patient.key AS subject_id,
           drug.label AS drug_name
    FROM graph_edges AS rx
    JOIN graph_nodes AS patient
        ON patient.node_id = rx.source_id AND patient.node_type = 'Patient'
    JOIN graph_edges AS dg
        ON dg.source_id = rx.target_id
       AND dg.relationship = 'DRUG_GENERIC'
       AND dg.evidence_document_id = rx.evidence_document_id
    JOIN graph_nodes AS drug ON drug.node_id = dg.target_id
    WHERE rx.relationship = 'RXNORM_CODE'
),
all_patients AS (
    SELECT DISTINCT key AS subject_id
    FROM graph_nodes
    WHERE node_type = 'Patient'
),
on_primary AS (
    SELECT DISTINCT subject_id
    FROM drug_use
    WHERE lower(drug_name) LIKE '%' || lower($primary_drug) || '%'
),
with_interacting AS (
    SELECT DISTINCT subject_id
    FROM drug_use
    WHERE EXISTS (
        SELECT 1
        FROM (SELECT unnest(string_split($interacting_terms, ',')) AS term)
        WHERE term <> ''
          AND lower(drug_name) LIKE '%' || lower(term) || '%'
    )
)
SELECT 1 AS step, 'all_patients' AS key, count(*) AS patients
FROM all_patients
UNION ALL
SELECT 2, 'on_primary_drug', count(*)
FROM on_primary
UNION ALL
SELECT 3, 'with_interacting_drug', count(*)
FROM on_primary
WHERE subject_id IN (SELECT subject_id FROM with_interacting)
ORDER BY step
