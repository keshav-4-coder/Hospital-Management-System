import sqlite3
import unittest
from datetime import datetime, timedelta

from hospital.records import Problem, Records, add_example

SITA = ('Sita', 'Gurung', '1991-06-14', '980-000 0001', 'Maitidevi', 'Fever', 'Typhoid')


class RecordTests(unittest.TestCase):
    def setUp(self):
        self.time = datetime(2026, 3, 2, 10, 15)
        self.records = Records(now=lambda: self.time)
        self.anita = self.records.save_doctor('Dr. Anita Koirala', 'General medicine')
        self.bikash = self.records.save_doctor('Bikash Shrestha', 'Children')
        self.sita = self.records.save_patient(*SITA)

    def refuses(self, part, action, *values):
        with self.assertRaises(Problem) as caught:
            action(*values)
        self.assertIn(part, str(caught.exception))

    def test_appointment_remembers_the_right_doctor_and_patient(self):
        self.records.book(self.sita, self.anita, '2026-03-03', '09:00')
        found = self.records.appointments()[0]
        self.assertEqual((found['doctor'], found['patient'], found['starts']), ('Anita Koirala', 'Sita Gurung', '2026-03-03 09:00'))

    def test_nobody_is_in_two_places_at_once(self):
        ram = self.records.save_patient('Ram', *SITA[1:])
        self.records.book(self.sita, self.anita, '2026-03-03', '09:00')
        self.refuses('isn’t free', self.records.book, ram, self.anita, '2026-03-03', '09:00')
        self.refuses('isn’t free', self.records.book, self.sita, self.bikash, '2026-03-03', '09:00')
        with self.assertRaises(sqlite3.IntegrityError):  # Even if two desks pass the check at the same moment
            self.records.db.execute("INSERT INTO appointments (patient_id, doctor_id, starts) VALUES (?, ?, '2026-03-03 09:00')", (ram, self.anita))

    def test_free_times_leave_out_the_past(self):
        self.assertEqual(self.records.free_times(self.anita, self.sita, '2026-03-02')[0], '10:30')
        self.assertEqual(len(self.records.free_times(self.anita, self.sita, '2026-03-03')), 16)
        self.refuses('passed', self.records.free_times, self.anita, self.sita, '2026-03-01')
        self.refuses('like 2026-03-03', self.records.free_times, self.anita, self.sita, '3 March')

    def test_cancelling_frees_the_time(self):
        first = self.records.book(self.sita, self.anita, '2026-03-03', '09:00')
        self.records.cancel(first)
        self.records.book(self.sita, self.anita, '2026-03-03', '09:00')
        self.refuses('still to come', self.records.cancel, first)

    def test_discharge_cancels_only_what_is_still_to_come(self):
        self.records.book(self.sita, self.anita, '2026-03-02', '11:00')
        self.records.book(self.sita, self.anita, '2026-03-05', '11:00')
        self.time += timedelta(days=1)
        self.assertEqual(self.records.discharge(self.sita), 1)
        self.assertEqual([a['cancelled'] for a in self.records.appointments(past=True)], [0])
        self.assertEqual((len(self.records.patients()), len(self.records.patients(discharged=True))), (0, 1))
        self.refuses('discharged', self.records.book, self.sita, self.anita, '2026-03-06', '11:00')
        self.records.readmit(self.sita)
        self.assertEqual(self.records.patients()[0]['admitted'], '2026-03-03')

    def test_a_busy_doctor_cannot_be_removed(self):
        self.records.give_doctor(self.sita, self.anita)
        self.refuses('1 patient.', self.records.remove_doctor, self.anita)
        self.records.give_doctor(self.sita, self.bikash)
        booked = self.records.book(self.sita, self.anita, '2026-03-05', '11:00')
        self.refuses('appointments', self.records.remove_doctor, self.anita)
        self.records.cancel(booked)
        self.records.remove_doctor(self.anita)
        self.assertEqual([d['name'] for d in self.records.doctors()], ['Bikash Shrestha'])

    def test_age_counts_birthdays(self):
        self.assertEqual([self.records.age(born) for born in ('2000-03-02', '2000-03-03', '2026-01-01')], [26, 25, 0])

    def test_bad_details_are_refused(self):
        self.refuses('date of birth', self.records.save_patient, 'A', 'B', '14/06/1991', *SITA[3:])
        self.refuses('date of birth', self.records.save_patient, 'A', 'B', '2027-01-01', *SITA[3:])
        self.refuses('phone', self.records.save_patient, 'A', 'B', '1991-06-14', 'abc', *SITA[4:])
        self.refuses('first name', self.records.save_patient, '  ', *SITA[1:])
        self.refuses('already', self.records.save_doctor, 'anita koirala', 'general medicine')

    def test_search_covers_doctors_and_odd_letters(self):
        self.records.give_doctor(self.sita, self.anita)
        self.records.save_patient('Ram', 'Rai', *SITA[2:6], '100% unknown')
        names = lambda search: [p['first_name'] for p in self.records.patients(search)]
        self.assertEqual([names('gurung sita'), names('koirala'), names('%'), names('zz')], [['Sita'], ['Sita'], ['Ram'], []])

    def test_passwords_are_never_stored(self):
        self.assertTrue(self.records.is_new())
        self.refuses('8 characters', self.records.add_staff, 'desk', 'short')
        self.records.add_staff('desk', 'river-stone')
        self.records.sign_in('desk', 'river-stone')
        self.refuses('don’t match', self.records.sign_in, 'desk', 'river-stones')
        self.refuses('don’t match', self.records.sign_in, 'nobody', 'river-stone')
        self.assertNotIn('river-stone', '\n'.join(self.records.db.iterdump()))

    def test_reports_add_up(self):
        records = Records(now=lambda: self.time)
        add_example(records)
        doctors, illnesses, months = (dict(rows) for _, rows in records.reports())
        self.assertEqual((sum(doctors.values()), sum(illnesses.values()), months), (7, 7, {'March 2026': 6}))
        self.assertEqual(illnesses['Typhoid'], 2)
