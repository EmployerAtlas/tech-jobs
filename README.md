# TechJobs

The source code of [tech-jobs.employer-atlas.com](https://tech-jobs.employer-atlas.com/): a small job board for tech jobs, with one address per technology.

- [/kubernetes](https://tech-jobs.employer-atlas.com/kubernetes) and [/langchain](https://tech-jobs.employer-atlas.com/langchain) show only jobs whose ad names that technology. About 300 technologies have a page.
- Every filter is part of the address, so any list can be shared: [/python?where=berlin&workplace=Remote](https://tech-jobs.employer-atlas.com/python?where=berlin&workplace=Remote).
- The jobs that are most about the technology come first: named in the title, then named several times, once, and only as an example.
- `/envoy.svg` and `/envoy-dark.svg` are charts for a README. A link to `/envoy?ref=readme` is counted: one number per day and technology, nothing about the visitor.
- The map shows the jobs per city for the current list. Click a dot or a country to filter.

Python standard library only, no packages to install. The pages work without JavaScript, except for the map.

<img width="949" height="417" alt="image" src="https://github.com/user-attachments/assets/6de23b4f-389f-471b-93de-228f5d977cca" />


## Try it

```
python3 make_sample.py sample.jsonl
python3 build.py board.sqlite --export sample.jsonl --min-jobs 1
BOARD_FILE=board.sqlite python3 server.py
```

Then open http://127.0.0.1:8794/. The sample ads are invented. The job data behind the live board is not part of this repository.

## How it works

`build.py` reads a file with one job ad per line, keeps the tech jobs, finds the technologies each ad names and writes one SQLite file. `server.py` turns that file into pages. A new file is picked up without a restart.

| File | What it holds |
|---|---|
| `technologies.txt` | the technologies and the pattern that finds each one; words such as "Go" or "Spark" only count next to a fitting word |
| `techs.py` | their addresses and other spellings (`/k8s` leads to `/kubernetes`) |
| `title_rules.json` | which job titles count as tech, in several languages |
| `geo.py`, `places.txt` | where each city is on the map |
| `charts/` | job ad charts for some technologies |
| `static/` | styles, map and icons |

A technology is missing or matched wrongly? Add or change its line in `technologies.txt`, run `python3 -m unittest test_board` and open a pull request.

## Fields of a job ad

Required: `id`, `title`, `organization`, `url` (https), `date_posted`, `last_seen_at`, `description_text`, `countries_derived` (list), and `connector_text_ok` (true when the text may be shown publicly).
Optional: `cities_derived`, `regions_derived`, `date_valid_through`, `ai_work_arrangement`, `ai_employment_type`, `ai_salary_min_value`, `ai_salary_max_value`, `ai_salary_currency`, `ai_salary_unit_text`.

## Licences

Code: MIT. City names and positions: [GeoNames](https://www.geonames.org/), CC BY 4.0. Country shapes: Natural Earth via world-atlas, public domain. Font: DM Sans, SIL Open Font License (`static/dm-sans-OFL.txt`).
