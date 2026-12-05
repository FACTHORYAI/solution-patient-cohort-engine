-- Patients with a recorded prescription of a drug, by calendar month of the note.
-- $drug_name matches anywhere in the drug name, case-insensitive.
SELECT CAST(date_trunc('month', rx.valid_from) AS DATE) AS month,
       count(DISTINCT patient.key) AS patients
FROM graph_edges AS rx
JOIN graph_nodes AS patient
    ON patient.node_id = rx.source_id AND patient.node_type = 'Patient'
JOIN graph_edges AS dg
    ON dg.source_id = rx.target_id
   AND dg.relationship = 'DRUG_GENERIC'
   AND dg.evidence_document_id = rx.evidence_document_id
JOIN graph_nodes AS drug ON drug.node_id = dg.target_id
WHERE rx.relationship = 'RXNORM_CODE'
  AND lower(drug.label) LIKE '%' || lower($drug_name) || '%'
GROUP BY month
ORDER BY month
