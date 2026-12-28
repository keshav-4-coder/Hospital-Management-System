"""Every rule and every record. The screens in app.py only ask questions and show answers."""

import hashlib
import hmac
import re
import secrets
import sqlite3
from datetime import date, datetime, time, timedelta

OPENS, CLOSES = time(9), time(17)
SLOT = timedelta(minutes=30)

SCHEMA = """
CREATE TABLE IF NOT EXISTS staff (username TEXT PRIMARY KEY, salt BLOB NOT NULL, password BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS doctors (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, speciality TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS patients (
    id INTEGER PRIMARY KEY, first_name TEXT NOT NULL, surname TEXT NOT NULL, born TEXT NOT NULL, phone TEXT NOT NULL,
    address TEXT NOT NULL, symptoms TEXT NOT NULL, illness TEXT NOT NULL,
    doctor_id INTEGER REFERENCES doctors (id), admitted TEXT NOT NULL, discharged TEXT
);
CREATE TABLE IF NOT EXISTS appointments (
    id INTEGER PRIMARY KEY, patient_id INTEGER NOT NULL REFERENCES patients (id), doctor_id INTEGER NOT NULL REFERENCES doctors (id),
    starts TEXT NOT NULL, cancelled INTEGER NOT NULL DEFAULT 0
);
-- The database itself refuses to put a doctor or a patient in two places at once.
CREATE UNIQUE INDEX IF NOT EXISTS one_per_doctor ON appointments (doctor_id, starts) WHERE NOT cancelled;
CREATE UNIQUE INDEX IF NOT EXISTS one_per_patient ON appointments (patient_id, starts) WHERE NOT cancelled;
"""


class Problem(Exception):
    """Something the person at the desk can fix. The message is shown to them."""


def _hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def _text(value, what, longest=200):
    value = ' '.join(value.split())
    if not value:
        raise Problem(f'Add {what}.')
    if len(value) > longest:
        raise Problem(f'Keep {what} under {longest} letters.')
    return value


class Records:
    def __init__(self, path=':memory:', now=datetime.now):
        self.now = now
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA foreign_keys = ON')
        self.db.executescript(SCHEMA)

    def _all(self, sql, *values):
        return self.db.execute(sql, values).fetchall()

    def _one(self, sql, *values):
        return self.db.execute(sql, values).fetchone()

    def _do(self, sql, *values):
        with self.db:
            return self.db.execute(sql, values).lastrowid

    def _stamp(self):
        return self.now().isoformat(' ', 'minutes')

    # ---- Signing in ----

    def is_new(self):
        return self._one('SELECT 1 FROM staff') is None

    def add_staff(self, username, password):
        username = _text(username, 'a username', 40)
        if len(password) < 8:
            raise Problem('Use a password of at least 8 characters.')
        salt = secrets.token_bytes(16)
        self._do('INSERT OR REPLACE INTO staff VALUES (?, ?, ?)', username, salt, _hash(password, salt))

    def sign_in(self, username, password):
        staff = self._one('SELECT * FROM staff WHERE username = ?', username.strip())
        right = staff and hmac.compare_digest(_hash(password, staff['salt']), staff['password'])
        if not right:
            raise Problem('That username and password don’t match.')

    # ---- Doctors ----

    def doctors(self):
        return self._all(
            'SELECT d.*, (SELECT COUNT(*) FROM patients p WHERE p.doctor_id = d.id AND p.discharged IS NULL) AS patients,'
            ' (SELECT MIN(starts) FROM appointments a WHERE a.doctor_id = d.id AND NOT a.cancelled AND a.starts >= ?) AS next'
            ' FROM doctors d WHERE active ORDER BY name', self._stamp())

    def doctor(self, doctor_id):
        found = self._one('SELECT * FROM doctors WHERE id = ? AND active', doctor_id)
        if not found:
            raise Problem('That doctor isn’t here any more.')
        return found

    def save_doctor(self, name, speciality, doctor_id=None):
        name = re.sub(r'^dr\.?\s+', '', _text(name, 'a name', 80), flags=re.I)
        speciality = _text(speciality, 'a speciality', 60)
        if self._one('SELECT 1 FROM doctors WHERE name = ? COLLATE NOCASE AND speciality = ? COLLATE NOCASE AND active AND id IS NOT ?',
                     name, speciality, doctor_id):
            raise Problem(f'Dr {name} is already in {speciality}.')
        if doctor_id:
            self._do('UPDATE doctors SET name = ?, speciality = ? WHERE id = ?', name, speciality, doctor_id)
            return doctor_id
        return self._do('INSERT INTO doctors (name, speciality) VALUES (?, ?)', name, speciality)

    def remove_doctor(self, doctor_id):
        name = self.doctor(doctor_id)['name']
        if count := self._one('SELECT COUNT(*) FROM patients WHERE doctor_id = ? AND discharged IS NULL', doctor_id)[0]:
            raise Problem(f'Dr {name} still has {count} patient{"s" * (count > 1)}. Give them another doctor first.')
        if self._one('SELECT 1 FROM appointments WHERE doctor_id = ? AND NOT cancelled AND starts >= ?', doctor_id, self._stamp()):
            raise Problem(f'Dr {name} still has appointments coming up. Cancel them first.')
        self._do('UPDATE doctors SET active = 0 WHERE id = ?', doctor_id)

    # ---- Patients ----

    def patients(self, search='', discharged=False):
        words = search.split()
        match = ' AND '.join(["(p.first_name || ' ' || p.surname || ' ' || p.phone || ' ' || p.illness || ' ' || COALESCE(d.name, '')) LIKE ? ESCAPE '!'"] * len(words))
        likes = ['%' + re.sub(r'([!%_])', r'!\1', word) + '%' for word in words]
        return self._all(
            'SELECT p.*, d.name AS doctor, (SELECT MIN(starts) FROM appointments a WHERE a.patient_id = p.id AND NOT a.cancelled AND a.starts >= ?) AS next'
            f' FROM patients p LEFT JOIN doctors d ON d.id = p.doctor_id WHERE p.discharged IS {"NOT" if discharged else ""} NULL'
            + (f' AND {match}' if match else '') + ' ORDER BY p.surname COLLATE NOCASE, p.first_name COLLATE NOCASE', self._stamp(), *likes)

    def patient(self, patient_id):
        found = self._one('SELECT * FROM patients WHERE id = ?', patient_id)
        if not found:
            raise Problem('There’s no such patient.')
        return found

    def age(self, born):
        born, today = date.fromisoformat(born), self.now().date()
        return today.year - born.year - ((today.month, today.day) < (born.month, born.day))

    def save_patient(self, first_name, surname, born, phone, address, symptoms, illness, patient_id=None):
        try:
            birthday = date.fromisoformat(born.strip())
        except ValueError:
            raise Problem('Write the date of birth like 1998-04-23.') from None
        if not date(1900, 1, 1) <= birthday <= self.now().date():
            raise Problem('Check the date of birth.')
        digits = re.sub(r'[\s-]', '', phone)
        if not re.fullmatch(r'\+?\d{7,15}', digits):
            raise Problem('Check the phone number. It should have 7 to 15 digits.')
        values = (_text(first_name, 'a first name', 60), _text(surname, 'a surname', 60), birthday.isoformat(), digits,
                  _text(address, 'an address'), _text(symptoms, 'the symptoms', 500), _text(illness, 'an illness, or “Not known yet”', 60))
        if patient_id:
            self._do('UPDATE patients SET first_name = ?, surname = ?, born = ?, phone = ?, address = ?, symptoms = ?, illness = ? WHERE id = ?', *values, patient_id)
            return patient_id
        return self._do('INSERT INTO patients (first_name, surname, born, phone, address, symptoms, illness, admitted) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                        *values, self.now().date().isoformat())

    def _staying(self, patient_id):
        patient = self.patient(patient_id)
        if patient['discharged']:
            raise Problem(f'{patient["first_name"]} {patient["surname"]} has been discharged.')
        return patient

    def give_doctor(self, patient_id, doctor_id):
        self._staying(patient_id)
        self.doctor(doctor_id)
        self._do('UPDATE patients SET doctor_id = ? WHERE id = ?', doctor_id, patient_id)

    def discharge(self, patient_id):
        """Ends a stay and cancels what was still planned. Returns how many appointments that was."""
        self._staying(patient_id)
        with self.db:
            planned = self.db.execute('UPDATE appointments SET cancelled = 1 WHERE patient_id = ? AND NOT cancelled AND starts >= ?',
                                      (patient_id, self._stamp())).rowcount
            self.db.execute('UPDATE patients SET discharged = ? WHERE id = ?', (self.now().date().isoformat(), patient_id))
        return planned

    def readmit(self, patient_id):
        patient = self.patient(patient_id)
        if not patient['discharged']:
            raise Problem('This patient hasn’t been discharged.')
        gone = patient['doctor_id'] and not self._one('SELECT 1 FROM doctors WHERE id = ? AND active', patient['doctor_id'])
        self._do('UPDATE patients SET discharged = NULL, admitted = ?, doctor_id = ? WHERE id = ?',
                 self.now().date().isoformat(), None if gone else patient['doctor_id'], patient_id)

    # ---- Appointments ----

    def appointments(self, past=False):
        return self._all(
            "SELECT a.*, p.first_name || ' ' || p.surname AS patient, d.name AS doctor, d.speciality FROM appointments a"
            ' JOIN patients p ON p.id = a.patient_id JOIN doctors d ON d.id = a.doctor_id'
            f' WHERE a.starts {"<" if past else ">="} ? ORDER BY a.starts {"DESC" if past else ""}, d.name', self._stamp())

    def free_times(self, doctor_id, patient_id, day):
        """Half hours when both of them are free."""
        try:
            day = date.fromisoformat(day.strip())
        except ValueError:
            raise Problem(f'Write the date like {self.now().date() + timedelta(days=1)}.') from None
        if day < self.now().date():
            raise Problem('That day has passed.')
        busy = {row['starts'] for row in self._all(
            'SELECT starts FROM appointments WHERE NOT cancelled AND (doctor_id = ? OR patient_id = ?) AND starts LIKE ?', doctor_id, patient_id, f'{day}%')}
        at, free = datetime.combine(day, OPENS), []
        while at < datetime.combine(day, CLOSES):
            stamp = at.isoformat(' ', 'minutes')
            if at > self.now() and stamp not in busy:
                free.append(stamp[11:])
            at += SLOT
        return free

    def book(self, patient_id, doctor_id, day, at):
        self._staying(patient_id)
        self.doctor(doctor_id)
        if at not in self.free_times(doctor_id, patient_id, day):
            raise Problem('That time isn’t free. Choose another one.')
        try:
            return self._do('INSERT INTO appointments (patient_id, doctor_id, starts) VALUES (?, ?, ?)', patient_id, doctor_id, f'{day.strip()} {at}')
        except sqlite3.IntegrityError:
            raise Problem('Someone has just taken that time. Choose another one.') from None

    def cancel(self, appointment_id):
        found = self._one('SELECT * FROM appointments WHERE id = ?', appointment_id)
        if not found or found['cancelled'] or found['starts'] < self._stamp():
            raise Problem('Only an appointment that is still to come can be cancelled.')
        self._do('UPDATE appointments SET cancelled = 1 WHERE id = ?', appointment_id)

    # ---- Reports ----

    def reports(self):
        """(title, [(name, count)]) for each chart."""
        return [
            ('Patients for each doctor', [(f'Dr {d["name"]}', d['patients']) for d in self.doctors()]
             + [('No doctor yet', self._one('SELECT COUNT(*) FROM patients WHERE doctor_id IS NULL AND discharged IS NULL')[0])]),
            ('Patients by illness', [tuple(row) for row in self._all(
                'SELECT MIN(illness), COUNT(*) FROM patients WHERE discharged IS NULL GROUP BY LOWER(illness) ORDER BY 2 DESC, 1 LIMIT 10')]),
            ('Appointments by month', [(date.fromisoformat(month + '-01').strftime('%B %Y'), count) for month, count in self._all(
                'SELECT SUBSTR(starts, 1, 7) AS month, COUNT(*) FROM appointments WHERE NOT cancelled GROUP BY month ORDER BY month DESC LIMIT 6')][::-1]),
        ]


def add_example(records):
    """Made-up people to try things with."""
    today = records.now().date()
    doctors = [records.save_doctor(*d) for d in (('Anita Koirala', 'General medicine'), ('Bikash Shrestha', 'Children'), ('Meera Joshi', 'Heart'), ('Rajan Tamang', 'Bones and joints'))]
    people = [
        ('Sita', 'Gurung', '1991-06-14', '9800000001', 'Maitidevi, Kathmandu', 'Fever and headache for three days', 'Typhoid', 0),
        ('Hari', 'Gurung', '1988-02-02', '9800000002', 'Maitidevi, Kathmandu', 'Fever', 'Typhoid', 0),
        ('Pema', 'Lama', '2019-11-30', '9800000003', 'Boudha, Kathmandu', 'Cough that is worse at night', 'Asthma', 1),
        ('Ram', 'Adhikari', '1957-08-19', '9800000004', 'Patan, Lalitpur', 'Chest pain when climbing stairs', 'Angina', 2),
        ('Nisha', 'Karki', '2001-03-08', '9800000005', 'Suryabinayak, Bhaktapur', 'Swollen wrist after a fall', 'Fracture', 3),
        ('Dawa', 'Sherpa', '1979-12-25', '9800000006', 'Naxal, Kathmandu', 'Tired and often thirsty', 'Diabetes', 0),
        ('Kiran', 'Rai', '1995-09-09', '9800000007', 'Kirtipur, Kathmandu', 'Stomach pain', 'Not known yet', None),
    ]
    for i, (*person, doctor) in enumerate(people):
        patient = records.save_patient(*person)
        if doctor is not None:
            records.give_doctor(patient, doctors[doctor])
            records.book(patient, doctors[doctor], str(today + timedelta(days=1 + i % 4)), f'{9 + i:02}:{"30" if i % 2 else "00"}')
