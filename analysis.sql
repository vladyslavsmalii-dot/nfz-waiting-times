-- Waiting times for specialists in Poland (DuckDB SQL)
-- Input: the table created by "python nfz.py download"

-- 1. Load the table: one row = one queue in one clinic
CREATE OR REPLACE TABLE queues AS
SELECT * FROM read_csv('queues_2026-12-25.csv');


-- 2. Coverage: queues in the central e-registration have no statistics here
SELECT benefit,
       in_central_registration,
       count(*)            AS queues,
       count(average_days) AS with_statistics
FROM queues
WHERE case_type = 'stabilny'
GROUP BY benefit, in_central_registration
ORDER BY benefit, in_central_registration;


-- 3. Small table for the first question: where is the wait for an ophthalmologist shorter?
CREATE OR REPLACE TABLE okulist AS
SELECT province     AS region,
       locality     AS city,
       provider     AS clinic,
       awaiting     AS people,
       average_days AS days
FROM queues
WHERE benefit = 'ŚWIADCZENIA Z ZAKRESU OKULISTYKI'
  AND case_type = 'stabilny'
  AND average_days IS NOT NULL;

SELECT region, median(days) AS median_days
FROM okulist
GROUP BY region
ORDER BY median_days;


-- 4. Check: does the answer hold without the queues where nobody is waiting?
SELECT region, median(days) AS median_days
FROM okulist
WHERE people > 0
GROUP BY region
ORDER BY median_days;


-- 5. Check: what does a wait of 0 days mean when people are waiting?
--    removed = people who left the queue during the month
SELECT average_days = 0 AS zero_days,
       removed = 0      AS nobody_left_the_queue,
       count(*)         AS queues
FROM queues
WHERE case_type = 'stabilny'
  AND awaiting > 0
GROUP BY zero_days, nobody_left_the_queue
ORDER BY zero_days, nobody_left_the_queue;


-- 6. Table for the Power BI dashboard
--    Endocrinology and pulmonology are excluded: over half of their queues have no statistics
CREATE OR REPLACE TABLE dashboard AS
SELECT CASE
         WHEN benefit LIKE '%OKULISTYKI%'         THEN 'Okulista'
         WHEN benefit LIKE '%DERMATOLOGICZNA%'    THEN 'Dermatolog'
         WHEN benefit LIKE '%ALERGOLOGICZNA%'     THEN 'Alergolog'
         WHEN benefit LIKE '%REUMATOLOGICZNA%'    THEN 'Reumatolog'
         WHEN benefit LIKE '%DIABETOLOGII%'       THEN 'Diabetolog'
         WHEN benefit LIKE '%GASTROENTEROLOGII%'  THEN 'Gastrolog'
         WHEN benefit LIKE '%NEUROLOGII%'         THEN 'Neurolog'
         WHEN benefit LIKE '%ORTOPEDII%'          THEN 'Ortopeda'
         WHEN benefit LIKE '%OTOLARYNGOLOGII%'    THEN 'Laryngolog'
         WHEN benefit LIKE '%UROLOGII%'           THEN 'Urolog'
       END          AS doctor,
       case_type,
       province     AS region,
       county,
       provider     AS clinic,
       awaiting     AS people,
       average_days AS days
FROM queues
WHERE awaiting > 0
  AND benefit NOT LIKE '%ENDOKRYNOLOGII%'
  AND benefit NOT LIKE '%GRUŹLICY%';

COPY dashboard TO 'dashboard.csv' (HEADER);


-- 7. Results by specialty (stable cases)
SELECT doctor,
       count(*)                                AS queues,
       median(days)                            AS median_days,
       round(100 * avg((days > 90)::INT))      AS over_90_days_pct
FROM dashboard
WHERE case_type = 'stabilny'
GROUP BY doctor
ORDER BY median_days DESC;


-- 8. Check: does the answer hold with the NFZ forecast for new patients?
--    average_days = how long recently admitted patients waited
--    pcus         = forecast for a new patient, stored as text such as "4 mies. 2 tyg."
CREATE OR REPLACE TABLE forecast_check AS
SELECT benefit,
       province     AS region,
       average_days AS actual_days,
       coalesce(try_cast(regexp_extract(pcus, '(\d+) mies', 1) AS INTEGER), 0) * 30.4
     + coalesce(try_cast(regexp_extract(pcus, '(\d+) ty', 1)   AS INTEGER), 0) * 7
     + coalesce(try_cast(regexp_extract(pcus, '(\d+) d', 1)    AS INTEGER), 0) AS forecast_days
FROM queues
WHERE case_type = 'stabilny'
  AND awaiting > 0
  AND pcus IS NOT NULL;

SELECT region,
       median(actual_days)          AS actual,
       round(median(forecast_days)) AS forecast
FROM forecast_check
WHERE benefit = 'ŚWIADCZENIA Z ZAKRESU OKULISTYKI'
GROUP BY region
ORDER BY forecast;
