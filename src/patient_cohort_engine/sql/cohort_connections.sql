-- The edges a graph of the cohort needs: each cohort patient joined to each drug that put
-- them in the cohort (the primary drug and every interacting drug), found along the graph's
-- medication path Patient -RXNORM_CODE-> RxNorm -DRUG_GENERIC-> Drug in one note. The
-- path is shown as one edge, relationship 'TAKES', one per patient and drug.
-- source_connections and target_connections are the number of edges the node has in the whole
-- set; nodes_total is the number of nodes in the whole set. $max_nodes keeps only edges whose
-- two ends are both among the first $max_nodes nodes by number of connections, ties by node
-- id. A node whose neighbours are all left out has no row. An empty cohort gives no rows.
WITH cohort_drugs AS (
    SELECT DISTINCT subject_id, lower(drug_name) AS drug_name
    FROM (
        SELECT subject_id, primary_drug AS drug_name FROM cohort
        UNION ALL
        SELECT subject_id, unnest(interacting_drugs) FROM cohort
    )
),
edges AS (
    SELECT DISTINCT
           patient.node_id AS source_id,
           drug.node_id AS target_id,
           'TAKES' AS relationship
    FROM cohort_drugs AS cd
    JOIN graph_nodes AS patient
        ON patient.node_type = 'Patient' AND patient.key = cd.subject_id
    JOIN graph_nodes AS drug
        ON drug.node_type = 'Drug' AND lower(drug.label) = cd.drug_name
    JOIN graph_edges AS rx
        ON rx.source_id = patient.node_id AND rx.relationship = 'RXNORM_CODE'
    JOIN graph_edges AS dg
        ON dg.source_id = rx.target_id
       AND dg.relationship = 'DRUG_GENERIC'
       AND dg.evidence_document_id = rx.evidence_document_id
       AND dg.target_id = drug.node_id
),
degree AS (
    SELECT node_id, count(*) AS connections
    FROM (
        SELECT source_id AS node_id FROM edges
        UNION ALL
        SELECT target_id FROM edges
    )
    GROUP BY node_id
),
ranked AS (
    SELECT node_id,
           connections,
           row_number() OVER (ORDER BY connections DESC, node_id) AS position
    FROM degree
)
SELECT e.source_id,
       s.label AS source_label,
       s.node_type AS source_type,
       e.target_id,
       t.label AS target_label,
       t.node_type AS target_type,
       e.relationship,
       rs.connections AS source_connections,
       rt.connections AS target_connections,
       (SELECT count(*) FROM degree) AS nodes_total
FROM edges AS e
JOIN graph_nodes AS s ON s.node_id = e.source_id
JOIN graph_nodes AS t ON t.node_id = e.target_id
JOIN ranked AS rs ON rs.node_id = e.source_id
JOIN ranked AS rt ON rt.node_id = e.target_id
WHERE rs.position <= $max_nodes
  AND rt.position <= $max_nodes
ORDER BY e.source_id, e.target_id, e.relationship
