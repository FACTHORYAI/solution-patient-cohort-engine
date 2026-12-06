-- The make-up of a cohort as counts of distinct patients, exactly what the app draws: one row
-- per dimension, value and series.
--   interacting_drug   each drug in interacting_drugs; a patient who takes several is counted
--                      under each, so these counts add up to more than the cohort. No series.
--   first_event_month  the month (YYYY-MM) of the patient's first cohort event (the earliest
--                      event_date of the patient in cohort). No series.
--   age_band           age in whole years at that first event: under_18, 18_39, 40_64, 65_79,
--                      80_plus; 'unknown' when there is no date of birth or it is after the event
--                      (a 29 February birthday comes on 1 March in a year without one). The series
--                      is the patient's gender as the notes spell it, 'unknown' when absent.
-- first_event_month and age_band each add up to the number of patients in the cohort. Only
-- values that occur are listed. An empty cohort gives no rows.
-- Order: dimension; first_event_month by month, ascending; the others by patients descending,
-- then value, then series.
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
    SELECT DISTINCT subject_id, 'interacting_drug' AS dimension, value, NULL::VARCHAR AS series
    FROM (SELECT subject_id, unnest(interacting_drugs) AS value FROM cohort)

    UNION ALL

    SELECT subject_id,
           'first_event_month',
           printf('%04d-%02d', year(first_event), month(first_event)),
           NULL::VARCHAR
    FROM profile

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
           END,
           gender
    FROM profile
)
SELECT dimension, value, count(DISTINCT subject_id) AS patients, series
FROM facts
GROUP BY dimension, value, series
ORDER BY dimension,
         CASE WHEN dimension = 'first_event_month' THEN 0 ELSE -count(DISTINCT subject_id) END,
         value,
         series NULLS LAST
