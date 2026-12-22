# Outpatient Appointment System: No-Show Prediction and Smart Scheduling

[![CI](https://github.com/cnrasili/noshow-smart-scheduling/actions/workflows/ci.yml/badge.svg)](https://github.com/cnrasili/noshow-smart-scheduling/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![React 19](https://img.shields.io/badge/react-19-61DAFB?logo=react&logoColor=black)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL 16](https://img.shields.io/badge/postgresql-16-4169E1?logo=postgresql&logoColor=white)

> An appointment booking system that predicts which patients will miss their appointment, overbooks only where the risk is high, and measures the effect with discrete-event simulation.

Outpatient clinics lose capacity when patients miss their appointments without notice, while overbooking every slot uniformly leads to congestion, long waiting times and physician overtime. This project builds a working appointment booking application in which a machine learning model estimates each patient's no-show probability at booking time. Slots are overbooked selectively, only where the no-show risk is high, and patients receive automated confirmation and reminder messages. The resulting schedules are evaluated with discrete-event simulation against fixed-interval booking: in a four-hour session the rule sees 3.13 more patients and cuts idle time by about 30 minutes; in return the mean wait rises from about 1.4 to 5.3 minutes, within the accepted 15-minute limit, and overtime by about 3.6 minutes ([results](docs/results-summary.md)). The system reports utilization, idle time and overtime on a separate administration screen.

The project is developed as an interdisciplinary study combining industrial engineering (appointment template design, overbooking policy, simulation) and computer engineering (web application, model-serving API, reminder engine).

## Contents

- [Scope](#scope)
- [Features](#features)
- [Architecture](#architecture)
- [Tech Stack](#tech-stack)
- [Getting Started](#getting-started)
- [Repository Structure](#repository-structure)
- [Development](#development)
- [Dataset](#dataset)
- [Shared Contracts](#shared-contracts)
- [Workflow](#workflow)
- [Project Status](#project-status)
  - [Awaiting the Advisor's Approval](#awaiting-the-advisors-approval)
- [Course](#course)
- [License](#license)
- [References](#references)

## Scope

- The project's single data source is the public Medical Appointment No Shows dataset (see [Dataset](#dataset)). The prediction model, the simulation and the application all use it; the application has only the dataset's patients and nothing the dataset does not have.
- The whole system has one department with fixed-length appointment slots. The dataset names no physician, so neither the simulation nor the application names or assigns one; capacity and results belong to the department.
- Selective overbooking is compared with fixed-interval booking.
- Real patient data and integration with hospital information systems are outside the scope.

## Features

| Area | What it does |
|---|---|
| **Booking application** | Patients choose a day and a time of the department "Aile Hekimliği" and manage their appointments. The slots of the next four weeks open automatically from the working hours, without official holidays. The department's staff see the daily patient list, record attendance and open later days. Patients log in with their dataset patient number, the department with its username; accounts are opened by the hospital, there is no registration. |
| **No-show prediction** | Each booking is scored with the patient's no-show probability, computed only from information known at booking time. |
| **Selective overbooking** | A booked slot accepts an extra patient only when every booked patient is likely to miss the appointment, within the slot capacity. The slot right before lunch and the neighbours of an overbooked slot take no extra patient, and at most one of the last three slots of the day does. Every decision is logged with its reason. |
| **Confirmation and reminders** | A confirmation SMS is sent at booking and a reminder SMS before the appointment; cancelled appointments stop their reminders. The SMS are demo messages addressed by the patient number and shown in the admin service; no phone number or e-mail address is used. |
| **Reminder A/B test** | Patients are split into reminder and control groups; the no-show rates of the groups are compared with a two-proportion z-test. |
| **Admin service** | Separate administration screen reachable only from the internal network, with its own administrator accounts, login protection and audit log. Opens login accounts for dataset patients. Shows the department's utilization, idle time, overtime, mean waiting time and overbooked slots per day with the number of appointments not marked yet, the model's decisions including upcoming appointments, the reminder A/B test and the demo SMS sent to patients. |
| **Simulation** | SimPy model of a clinic session that compares fixed-interval booking, overbooking rules and appointment templates on real appointment days, and an interactive full clinic day (40 slots of 12 minutes, 50 booking requests, no daily overbook limit) with a 12:00–13:00 lunch break, late arrivals and priority patients; a flagged life-threatening emergency interrupts the active consultation; the interactive screen shows it on 6 June 2016 with the one synthetic emergency record in [`simulation/data/synthetic_emergency_events.csv`](simulation/data/synthetic_emergency_events.csv). The screen also gives the statistics of the results, a calibration check of the risks and a replication test, and it explains every result in ready Turkish sentences chosen by the numbers. Validated with deterministic checks and reviewed by the advisor on 6 December 2026. |
| **Model reports** | Data cleaning, the comparison of logistic regression, random forest and decision tree, AUC and calibration reports. |
| **Analyses** | Scripts that compare the KPI screen with the simulation, check the model's calibration and the service's risks, and test the reminder A/B flow end to end; their results are in `docs/`. |

## Architecture

```mermaid
flowchart LR
    U([Patient / Department staff]) --> FE[Web frontend<br/>React]
    A([Administrator]) --> ADM
    FE --> BE[Web backend<br/>FastAPI]
    BE -->|booking decision<br/>booking events| OS[Overbooking service<br/>FastAPI]
    BE --> DB[(PostgreSQL)]
    OS --> DB
    ADM[Admin service<br/>internal network only] -->|KPIs, A/B summary| OS
    ADM -->|login accounts| BE
    ADM --> DB
    ML[ML pipeline] -->|trained model| OS
    ML -->|no-show risks| SIM[SimPy simulation]
    SIM -->|saved day plans| DB
```

The web backend asks the overbooking service before every booking. The service computes the features, scores the patient with the model, applies the overbooking rule and schedules the confirmation and reminder SMS; these are demo messages stored in the database and shown in the admin service's SMS inbox. The admin service is a separate application for the hospital administration; it reads the KPIs from the overbooking service, opens login accounts through the web backend and is not reachable from the public website. All services share one PostgreSQL database with a single Alembic migration history; the simulation writes to it only when a day's plan is saved.

## Tech Stack

| Layer | Technology |
|---|---|
| Web frontend | React 19, React Router, TypeScript, Vite |
| Web backend | FastAPI, Pydantic |
| Overbooking service | FastAPI, Pydantic, APScheduler, scikit-learn, joblib |
| Admin service | FastAPI, Jinja2, Chart.js |
| Database | PostgreSQL 16, SQLAlchemy 2, Alembic |
| Prediction model | Python, pandas, scikit-learn, joblib |
| Simulation | Python, SimPy |
| Infrastructure | Docker Compose, GitHub Actions |
| Code quality | ruff, pytest, Vitest, oxlint, Prettier |

## Getting Started

Requirements: Docker Desktop (Windows, macOS) or Docker Engine with Compose (Linux), about 3 GB of disk space, and internet access for the first build. Start Docker before the first command.

1. Get the code and start all services:

   ```bash
   git clone https://github.com/cnrasili/noshow-smart-scheduling.git
   cd noshow-smart-scheduling
   docker compose up --build -d
   ```

   The first start also loads the public dataset into the database (see [Dataset](#dataset)).

2. Load the demo data, once on a new database:

   ```bash
   docker compose exec web-backend python -m web_backend.seed
   ```

   The seed invents nothing: it creates the department "Aile Hekimliği" with its working hours, staff account and slots, and opens login accounts for five dataset patients. The KPI screen and the model decisions fill with the bookings made in the web application; see the [demo scenario](overbooking-service/README.md#demo-scenario).

3. Create an administrator for the admin service; the command asks for a password twice:

   ```bash
   docker compose exec admin-service python -m admin_service.create_admin --email admin@hospital.local
   ```

4. Open the web application at http://localhost:5173 and log in with a demo account. All demo accounts use the password `demo1234`:

   | Account | Login | History in the dataset |
   |---|---|---|
   | Department "Aile Hekimliği" | Username `aile.hekimligi` | — |
   | Patient | Patient number `1421986987763` | 18 appointments, all missed |
   | Patient | Patient number `26886125921145` | 70 appointments, all attended |
   | Patient | Patient number `93779.52927` | 1 appointment |
   | Patient | Patient number `1411446711177` | 9 appointments, 3 missed |
   | Patient | Patient number `11241475371456` | 4 appointments, 1 missed |

   The patients are real patients of the public dataset, shown as `Hasta <PatientId>`. A database seeded by the earlier multi-department demo has to be recreated first: `docker compose down -v`, then `docker compose up --build -d`. The admin service at http://localhost:8002 uses the administrator from step 3.

5. Optional: opening patient accounts and resetting passwords in the admin service needs a shared secret. Without it the admin service shows the KPIs, but account management is disabled. Generate a random value:

   ```bash
   docker compose exec web-backend python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```

   Copy `.env.example` to `.env`, set `INTERNAL_API_TOKEN=` to the generated value, and apply it:

   ```bash
   docker compose up -d
   ```

After every `git pull`, run `docker compose up --build -d` again; it rebuilds the services, updates the database schema and adds dataset records the database does not have yet. The demo data steps are needed only once per database.

| Service | URL |
|---|---|
| Web application | http://localhost:5173 |
| Web backend API docs | http://localhost:8000/docs |
| Overbooking service API docs | http://localhost:8001/docs |
| Admin service (KPI screen) | http://localhost:8002 |
| Admin service SMS inbox (demo SMS) | http://localhost:8002/sms |
| PostgreSQL | `localhost:5432` |

Only the website (web application and web backend) is reachable from other machines; the overbooking service, the admin service and PostgreSQL are published on `127.0.0.1` only.

Default settings work without configuration. To change them, copy `.env.example` to `.env`.

<details>
<summary><b>Troubleshooting</b></summary>

| Problem | Solution |
|---|---|
| `error during connect` or `cannot find the file specified` | Start Docker Desktop and wait until it is running. |
| `port is already allocated` | Copy `.env.example` to `.env` and change the port of that service, for example `DB_PORT=5433`. |
| Code changes are not picked up | File watching uses polling in Docker; wait a few seconds or restart the service with `docker compose restart <service>`. |
| New features are missing after `git pull`, or the services were started with Docker Desktop's start button | The start button reuses the old images. Run `docker compose up --build -d`. |
| Database schema is out of date | Run `docker compose up --build migrate`. |
| Admin service answers 403 ("only available from the hospital network") | Your Docker setup reaches the container from another address. Add its network to `ADMIN_ALLOWED_NETWORKS` in `.env`; see the [admin service settings](admin-service/README.md#settings). |
| `requires a different Python` when installing without Docker | Use Python 3.12 or newer; Python 3.11 is not supported. |
| Start from a clean database | Run `docker compose down -v`. This deletes all local data. |

</details>

## Repository Structure

| Folder | Content |
|---|---|
| [`web/frontend/`](web/frontend/) | Patient and department interfaces |
| [`web/backend/`](web/backend/) | Booking API, login, slot generation, demo data |
| [`overbooking-service/`](overbooking-service/) | Model-serving REST API, overbooking rule engine, reminder jobs, A/B logging, KPI calculation, analysis scripts |
| [`admin-service/`](admin-service/) | Administration screen: administrator login, KPI screen, decisions page, SMS inbox, audit log |
| [`db/`](db/) | Shared SQLAlchemy models and Alembic migrations |
| [`ml/`](ml/) | Data preparation, no-show prediction models (logistic regression, random forest, decision tree), AUC and calibration |
| [`simulation/`](simulation/) | Appointment templates, overbooking policies, SimPy discrete-event simulation and its validation |
| [`docs/`](docs/) | Shared contracts between components (API, model features, KPI definitions, decisions) and the generated results and checks |

Each folder has its own README with setup and usage details; [`docs/README.md`](docs/README.md) lists the documents.

## Development

Each component can also be run without Docker with Python 3.12 or newer and Node.js 24; see its README. The checks that CI runs:

```bash
ruff check .
ruff format --check .
pytest db web/backend overbooking-service admin-service simulation ml
cd web/frontend && npm run lint && npm run format:check && npm test && npm run build
```

The simulation and model pipeline tests also need `numpy`, `pandas`, `simpy` and `scikit-learn`. Tests that need PostgreSQL run only when `NOSHOW_TEST_DATABASE_URL` points to a disposable database (see the [web backend README](web/backend/README.md)); CI starts one for them.

### Pinned Versions

The Docker images and CI install the exact Python package versions in [`constraints.txt`](constraints.txt); the frontend uses `package-lock.json`. To use the same versions locally (Python 3.12 or newer), add `-c constraints.txt` to `pip install`.

To upgrade, create a fresh Python 3.12 environment, install all components without the constraints file, run all checks above, and save the result:

```bash
pip install ruff numpy pandas simpy -e db -e "web/backend[dev]" -e "overbooking-service[dev]" -e "admin-service[dev]"
pip freeze --exclude-editable > constraints.txt
```

Keep the three comment lines at the top of the file, and generate it on Linux (for example in a `python:3.12-slim` container), since CI and Docker run on Linux.

When a pull request adds or upgrades a Python package, it also adds the exact version to `constraints.txt`; otherwise Docker and CI install that package unpinned.

## Dataset

The prediction model is trained on the public [Medical Appointment No Shows](https://www.kaggle.com/datasets/joniarroba/noshowappointments) dataset (Hoppen, 2016), which contains about 110,000 appointments from public clinics in Vitória, Brazil.

The dataset is the project's single data source; the rules for using it are in the [model features](docs/features.md#dataset-rules). It is stored at [`ml/data/raw/KaggleV2-May-2016.csv`](ml/data/raw/KaggleV2-May-2016.csv); `noshow-smart-scheduling-veriseti.csv` in the same folder is an identical copy that no code reads. The `migrate` service of Docker Compose loads it into the database on every start and adds only the records that are missing. Without Docker, load it from the repository root:

```bash
python -m noshow_db.load_dataset
```

The database then holds the dataset's 62,298 patients and their 110,521 appointments; the 6 rows the dataset rules leave out are skipped. A patient is shown as `Hasta <PatientId>`, and messages to the patient are demo SMS addressed by this number. The patient record still carries a technical e-mail address derived from the number, `<PatientId>@hasta.sehirhastanesi.example`, because the column is required; no message uses it.

The dataset is licensed under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) by its author and is used for non-commercial academic purposes only.

## Shared Contracts

Components depend on each other through the files below. Changes to them are agreed by all components involved.

| Document | Between |
|---|---|
| [API contract](docs/api-contract.md) | Web backend, overbooking service and admin service, including the shared database tables |
| [Model features](docs/features.md) | Prediction model, overbooking service and web backend |
| [Model export](ml/export_model.py) | Prediction model and overbooking service |
| [KPI definitions](docs/kpi-definitions.md) | Simulation and KPI screen |
| [Decisions](docs/decision-list.md) (`docs/decisions.json`) | Simulation, model pipeline and the overbooking service's settings |

## Workflow

- `main` always contains working code and only the maintainer updates it: teammates' changes come through reviewed pull requests; the maintainer's own changes are pushed directly after the checks pass locally.
- Each contributor works on one branch and keeps it up to date with `main` (`git merge origin/main`); the branches of the maintainer and of `hazarikizler` are not limited (`EXEMPT` in [`.github/scripts/cleanup_branches.py`](.github/scripts/cleanup_branches.py)). Older branches of other contributors are removed automatically by the `Branch cleanup` workflow; unmerged work is kept as an `archive/...` tag.
- Pull requests reference the issue they solve (`Closes #<number>`); open work is tracked in [GitHub Issues](https://github.com/cnrasili/noshow-smart-scheduling/issues).
- Each issue covers one component and has one assignee, or both IEN members when they share the work; its Scope section lists the files it may change. Work needed in another component is requested in a comment, not made in the same pull request.
- Commit messages are one line in the form `type: Imperative short message`, for example `feat: Add prediction endpoint` or `fix: Correct lead time calculation`.
- Database changes go through Alembic migrations in [`db/`](db/).
- New Python packages are added to [`constraints.txt`](constraints.txt) with their exact version (see [Pinned Versions](#pinned-versions)).
- Never commit secrets. Copy `.env.example` to `.env` and fill in local values. The public no-show dataset may be committed under `ml/data/raw/`.

## Project Status

| Component | Status |
|---|---|
| Booking application | Working: login by patient number, booking, cancellation, department views, attendance |
| Overbooking service | Working: prediction, overbooking decision, messages, A/B test, KPIs; checked against the model and the simulation ([KPI comparison](docs/kpi-comparison.md), [calibration](docs/calibration-check.md), [A/B check](docs/ab-check.md)) |
| Admin service | Working: administrator login, internal network restriction, KPI screen with the appointments not marked yet, A/B comparison, decisions page with upcoming appointments, SMS inbox, account management, audit log |
| Prediction model | Delivered: random forest (`random_forest-v1`), installed in the overbooking service |
| Overbooking rule | Decided rule in place since PR #64: threshold 0.30, at most 2 patients per slot; the daily limit was removed on 12 December 2026, and three slot rules limit where extra bookings go (approved by the advisor on 16 December 2026, PR #124) |
| Simulation | One department without physicians (#61): four-hour analytical sessions (20 slots of 12 minutes, 25 requests) on real appointment days, kept separate from the full-day interactive plan (40 slots, 50 requests, no daily overbook limit); life-threatening emergencies interrupt the active consultation (PR #88), and the interactive screen applies the one synthetic emergency record of `simulation/data/synthetic_emergency_events.csv` when its day, 6 June 2016, is selected, never in all-days runs (PR #95); the screen shows how far the following slots shift after a slot with two patients and reports the statistics of the shift; waits above 60 minutes are counted and explained, with no extra rule for them (#115); the result pages mark the decided template and name no winner (#120); the screen interprets its results with ready sentences, without a language model; validated with deterministic checks (#79) and reviewed by the advisor on 6 December 2026 ([advisor review](docs/decision-list.md#advisor-review-on-6-december-2026-settings-at-that-time), [face validity](docs/simulation-validation.md#face-validity)); a day's plan can be saved to the database |

### Awaiting the Advisor's Approval

Settings the project uses that the advisor has not approved yet. When the advisor answers, record the answer in [`docs/decision-list.md`](docs/decision-list.md) and remove the row.

| Item | Current setting | Where | Status |
|---|---|---|---|
| Calibration check limits | Expected calibration error (ECE) up to 2 points: calibrated; 2–5 points or a calibration slope outside 0.8–1.2: recalibration recommended; above 5 points: urgent | `simulation/app.py` (`CALIBRATION_ECE_OK`, `CALIBRATION_ECE_URGENT`, `CALIBRATION_SLOPE_RANGE`), calibration tab of the simulation screen | Project choice tied to the 0.30 threshold; left to the advisor by the project manager on 15 December 2026 |
| Simulation template | 12-minute slots: 20 slots and 25 requests in a four-hour session, 40 slots and 50 requests in a full day | [`docs/decisions.json`](docs/decisions.json), [`docs/decision-list.md`](docs/decision-list.md) | Project manager's decision of 14 December 2026; the advisor's review of 6 December covered the earlier 15-minute slots (16 slots and 20 requests, 32 slots and 40 requests) |
| Number of replications | 5 pilot passes, then as many passes as keep the simulation noise within 10 % (γ) of the 27-day data uncertainty; 14 passes at the screen's defaults | `simulation/app.py` (`replication_plan`), replication test of the simulation screen | Project choice for the advisor's request of 9 December 2026 (#101, task 6) |
| Placement of extra bookings | The requests fill the base slots first; only the requests left over can become extra bookings, in turn in the first and the second half of the session (morning and afternoon in a full day) | `simulation/clinic_sim.py` (`book`), #97 | In place since 8 December 2026 (PR #95), after the advisor's review of 6 December; the advisor's answer of 9 December covers the daily limit and the last slots, not this placement |

## Course

LMMF405 Interdisciplinary Project, Fall 2026–2027, Department of Industrial Engineering (Eng), Istanbul Arel University.

## License

The source code is released under the [MIT License](LICENSE). The dataset is subject to its own license (see [Dataset](#dataset)).

## References

Hoppen, J. (2016). *Medical appointment no shows* [Data set]. Kaggle. https://www.kaggle.com/datasets/joniarroba/noshowappointments
