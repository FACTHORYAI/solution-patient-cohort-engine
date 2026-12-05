-- The make-up of a cohort as counts of distinct patients: one row per dimension and value.
--   interacting_drug   each drug in interacting_drugs; a patient who takes several is counted
--                      under each, so these counts add up to more than the cohort
--   gender             the patient's gender as the notes spell it, 'unknown' when absent
--   age_band           age in whole years at the patient's first cohort event (the earliest
--                      event_date of the patient in cohort): under_18, 18_39, 40_64, 65_79,
--                      80_plus; 'unknown' when there is no date of birth or it is after the event
--                      (a 29 February birthday comes on 1 March in a year without one)
--   first_event_year   the calendar year of that first cohort event
-- Every dimension but interacting_drug adds up to the number of patients in the cohort.
-- Only values that occur are listed. An empty cohort gives no rows.
WITH first_event AS (
    SELECT subject_id, min(event_date) AS first_event
    FROM cohort
    GROUP BY subject_id
),
person AS (
    SELECT subject_id, max(gender) AS gender, max(date_of_birth) AS date_of_birth
    FROM notes
    GROUP BY subject_id
),
profile AS (
    SELECT f.subject_id,
           f.first_event,
           coalesce(p.gender, 'unknown') AS gender,
           -- whole years: the year difference, less one when the birthday has not come yet
           -- (a 29 February birthday comes on 1 March in a year without one)
           year(f.first_event) - year(p.date_of_birth)
               - CASE WHEN (month(f.first_event), day(f.first_event))
                         < (month(p.date_of_birth), day(p.date_of_birth))
                      THEN 1 ELSE 0 END AS age
    FROM first_event AS f
    LEFT JOIN person AS p ON p.subject_id = f.subject_id
),
facts AS (
    SELECT DISTINCT subject_id, 'interacting_drug' AS dimension, value
    FROM (SELECT subject_id, unnest(interacting_drugs) AS value FROM cohort)

    UNION ALL

    SELECT subject_id, 'gender', gender FROM profile

    UNION ALL

    SELECT subject_id,
           'age_band',
           CASE
               WHEN age IS NULL OR age < 0 THEN 'unknown'
               WHEN age < 18 THEN 'under_18'
               WHEN age < 40 THEN '18_39'
               WHEN age < 65 THEN '40_64'
               WHEN age < 80 THEN '65_79'
               ELSE '80_plus'
           END
    FROM profile

    UNION ALL

    SELECT subject_id, 'first_event_year', CAST(year(first_event) AS VARCHAR) FROM profile
)
SELECT dimension, value, count(DISTINCT subject_id) AS patients
FROM facts
GROUP BY dimension, value
ORDER BY dimension, patients DESC, value
