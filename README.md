# Hospital management system

Patients, doctors and appointments in a terminal, by keyboard or mouse.

![Patients](docs/patients.png)

| Booking | Reports |
| --- | --- |
| ![Booking an appointment](docs/book.png) | ![Reports](docs/reports.png) |

## What it does

- Keeps patients, their symptoms, their doctor and family staying at the same time
- Books half-hour appointments, and only offers times when the doctor and the patient are both free
- Discharges patients, cancels what was still planned, and can admit them again
- Shows patients for each doctor, illnesses and appointments by month
- Finds anyone by name, phone, illness or doctor as you type

## Run it

You need Python 3.11 or newer.

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
python -m hospital --example
```

Choose a username and password the first time. `--example` adds made-up patients, so leave it out to start empty. Records are saved in `hospital.db`.

| Key | Does |
| --- | --- |
| 1 to 4 | Patients, doctors, appointments, reports |
| N, E | New, change |
| A | Give a patient a doctor |
| B | Book an appointment |
| D | Discharge, remove or cancel |
| V | Discharged patients, or past appointments |
| / | Search |

## Test it

```bash
python -m unittest
```

There are 17 tests. Some press the real keys and read the screen.

## Built with

Python, SQLite and [Textual](https://textual.textualize.io).

```
hospital/records.py   every rule and every record
hospital/app.py       the screens
tests/
```

## Design decisions

**Nobody is booked twice.** The app only offers free times, and the database refuses a second booking even if two desks press the button at the same moment.

**Nothing is lost.** Discharged patients, removed doctors and cancelled appointments are hidden, not deleted.

**A date of birth, not an age.** An age is wrong within a year.

**Passwords are never saved.** Only a salted scrypt fingerprint is.

## Limits

- This is a student project, not for real patients. The records file isn't encrypted, so anyone who can open the file can read it
- Appointments run from 9:00 to 17:00, every day
- One computer at a time

## History

This began as university coursework by Keshav Thapa. In that version appointments went to the wrong doctor and were gone when you closed it. It is in the commit history.
