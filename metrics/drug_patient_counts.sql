-- How many distinct patients have a recorded prescription of each drug, most patients first.
-- $min_patients keeps only the drugs with at least that many patients.
SELECT drug.label AS drug_name,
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
GROUP BY drug.label
HAVING count(DISTINCT patient.key) >= $min_patients
ORDER BY patients DESC, drug_name
