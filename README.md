# How long do you wait for a specialist in Poland?

A Power BI dashboard that shows how long patients wait for ten types of specialists in each of Poland's 16 voivodeships, and in which clinics the wait is shortest. Built on open data from the National Health Fund (NFZ).

![Dashboard](dashboard.png)

**The question:** how much time does a patient save by going to a neighbouring voivodeship?

**One answer:** patients recently seen by an ophthalmologist in Wielkopolskie had typically waited 138 days. In neighbouring Łódzkie it was 41 days, which is 97 days less. The NFZ forecast for new patients points the same way: 143 days against 61.

## Results

Stable (non-urgent) cases, statistics for November 2026. "Typical wait" is the median across queues of the actual average wait of recently seen patients, not a forecast.

| Specialist | Typical wait, days | Queues with a wait over 90 days | Shortest wait | Longest wait |
|---|---|---|---|---|
| Gastroenterologist | 214 | 83% | lubelskie (128) | śląskie (383) |
| Ophthalmologist | 107 | 56% | łódzkie (41) | małopolskie (207) |
| Rheumatologist | 84 | 46% | lubelskie (38) | zachodniopomorskie (184) |
| Neurologist | 71 | 41% | lubelskie (35) | warmińsko-mazurskie (134) |
| Urologist | 64 | 35% | lubuskie (40) | świętokrzyskie (110) |
| Diabetologist | 56 | 31% | świętokrzyskie (28) | lubuskie (114) |
| Allergist | 53 | 33% | podlaskie (17) | zachodniopomorskie (98) |
| Orthopaedist | 52 | 24% | świętokrzyskie (28) | opolskie (78) |
| Dermatologist | 44 | 26% | łódzkie (19) | małopolskie (141) |
| ENT specialist | 33 | 19% | warmińsko-mazurskie (19) | podlaskie (84) |

No voivodeship is the best for every specialist, so the dashboard lets the user choose one.

## Actual wait or forecast?

NFZ publishes two different measures, and they answer different questions:

- **Actual average wait** (`average_days`): how long patients who were recently seen had waited. NFZ bases it on the last three months. The dashboard uses this one.
- **Forecast** (`pcus`): how long a new patient can expect to wait, estimated by NFZ. The API returns it as rounded text, for example "4 mies. 2 tyg.", and it is missing for 239 of the 9,521 queues.

I used the actual wait because it is a measured number in days. Then I checked whether the choice changes the answer (query 8 in `analysis.sql`). This check uses only the queues that have both values, so the actual waits differ slightly from the 138 and 41 days above:

| Ophthalmologist | Actual wait, days | Forecast, days |
|---|---|---|
| Wielkopolskie | 140 | 143 |
| Łódzkie | 44 | 61 |
| **Difference** | **96** | **82** |

The conclusion holds, although the forecast shows a smaller gain. For 7 of the 10 specialists the voivodeship with the shortest actual wait also has the shortest forecast, sometimes in a tie. For the other three (gastroenterologist, urologist, ENT specialist) it comes second by forecast.

## What surprised me

The longest wait in the dashboard is 1,034 days, almost three years, for a rheumatologist in Opolskie. My first question was whether such a number could be trusted at all. I compared it with another field in the data: NFZ's own forecast for a new patient in that queue is 33 months, so the wait really is that long. At the same time, only one person left the queue that month, so the exact number depends on very few patients. That is why I kept these extreme values and used the median, which they barely change.

What I would tell a patient: look beyond your own voivodeship before you join a queue.

## How it works

```mermaid
flowchart LR
    A[NFZ API] -->|nfz.py| B[CSV, 23 808 rows]
    B -->|analysis.sql, DuckDB| C[dashboard.csv, 17 792 rows]
    C --> D[Power BI dashboard]
```

| File | What it does |
|---|---|
| `nfz.py` | Downloads the queues from the NFZ API, 25 records at a time, with pauses, retries and resume after an interruption. Python standard library only |
| `analysis.sql` | Loads the data, checks it, answers the first question and prepares the table for Power BI |
| `nfz_dashboard.pbix` | The dashboard: a slicer by specialist, three KPI cards, a chart by voivodeship and a list of clinics. Selecting a voivodeship filters the list |

Two of the KPI cards are DAX measures:

```dax
Ponad 90 dni = AVERAGEX(dashboard, IF(dashboard[days] > 90, 1, 0))

Najszybciej = CONCATENATEX(TOPN(1, VALUES(dashboard[region]), CALCULATE(MEDIAN(dashboard[days])), ASC), dashboard[region], ", ")
```

## Decisions about the data

- **Median, not mean.** A few clinics have waits of several years, and they pull the mean up.
- **Very long waits are kept.** Only 6 of the 9,521 stable queues have a wait of 900 days or more, and the NFZ forecast for all six is between 22 and 33 months. Without them the ophthalmology median in Wielkopolskie changes from 138 to 135 days, and in Łódzkie it stays at 41.
- **Stable and urgent cases are never mixed.** NFZ lists every queue twice, once for each type.
- **Empty queues are excluded** (nobody waiting). The main finding holds either way: the gap between Wielkopolskie and Łódzkie is 93 days with them and 97 without.
- **A wait of 0 days usually means "no data".** In 102 of the 116 stable queues with a zero wait and people waiting, nobody left the queue that month. The clinic list hides these zeros. They stay in the medians, where their effect is small.

## Limitations

- **Cardiology, endocrinology and pulmonology are not covered.** Outpatient cardiology is absent from the dataset. More than half of the endocrinology and pulmonology queues have no statistics, and nearly all of those are marked as part of the central e-registration.
- **This is one snapshot** (downloaded on 25 December 2026). The API does not provide history, so there is no trend.
- **Some groups are small.** For example, there are only 8 rheumatology queues in opolskie, so that median is less reliable.
- **Children's clinics** are counted together with adult ones for allergology, dermatology and rheumatology.
- One queue may be listed at several addresses of the same clinic.

## Run it yourself

1. `python nfz.py test`, then `python nfz.py download` (about 20 minutes).
2. Run `analysis.sql` in [DuckDB](https://duckdb.org/). Change the file name in the first query to match your download date.
3. Open `nfz_dashboard.pbix` in Power BI Desktop and point it to your `dashboard.csv`.

## Data source

Narodowy Fundusz Zdrowia, API Terminy Leczenia: https://api.nfz.gov.pl/

The waiting times come from NFZ. The medians and percentages are my own calculations. This project is not affiliated with NFZ. Clinics' queues change, so check the current situation at https://terminyleczenia.nfz.gov.pl/ before planning a visit.
