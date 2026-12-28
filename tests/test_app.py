import unittest

from textual.widgets import DataTable, Select, Static, TabbedContent

from hospital.app import Booking, Desk, Form, Hospital
from hospital.records import Records


class AppTests(unittest.IsolatedAsyncioTestCase):
    async def start(self, pilot):
        await pilot.click('#username')
        await pilot.press(*'desk', 'enter', *'river-stone', 'enter')
        await pilot.pause()
        self.assertIsInstance(pilot.app.screen, Desk)

    async def test_first_start_makes_an_account_and_shows_everyone(self):
        app = Hospital(Records(), example=True)
        async with app.run_test(size=(110, 40)) as pilot:
            await self.start(pilot)
            self.assertEqual(app.screen.query_one('#patients-table', DataTable).row_count, 7)
            self.assertIn('Ram Adhikari', str(app.screen.query_one('#detail', Static).render()))

    async def test_a_wrong_password_stays_outside(self):
        records = Records()
        records.add_staff('desk', 'something-else')
        app = Hospital(records)
        async with app.run_test(size=(110, 40)) as pilot:
            await pilot.click('#username')
            await pilot.press(*'desk', 'enter', *'river-stone', 'enter')
            self.assertNotIsInstance(app.screen, Desk)
            self.assertIn('don’t match', str(app.screen.query_one('#wrong').render()))

    async def test_add_a_patient_after_a_mistake(self):
        app = Hospital(Records())
        async with app.run_test(size=(110, 50)) as pilot:
            await self.start(pilot)
            await pilot.press('n')
            for answer in ('Maya', 'Lama', '1990', '9800000000', 'Patan', 'Cough', 'Cold'):
                await pilot.press(*answer, 'enter')
            await pilot.pause()
            self.assertIsInstance(app.screen, Form)
            self.assertIn('1998-04-23', str(app.screen.query_one('#wrong').render()))
            app.screen.query_one('#born').value = '1990-01-01'
            await pilot.click('#go')
            await pilot.pause()
            self.assertEqual([p['first_name'] for p in app.records.patients()], ['Maya'])

    async def test_book_from_the_free_times(self):
        app = Hospital(Records(), example=True)
        async with app.run_test(size=(110, 50)) as pilot:
            await self.start(pilot)
            before = len(app.records.appointments())
            await pilot.press('b')
            await pilot.pause()
            self.assertIsInstance(app.screen, Booking)
            times = app.screen.query_one('#at', Select)
            free = app.records.free_times(app.screen.query_one('#doctor', Select).value, app.screen.query_one('#patient', Select).value, app.screen.query_one('#day').value)
            times.value = free[0]
            app.screen.go()
            await pilot.pause()
            self.assertEqual(len(app.records.appointments()), before + 1)

    async def test_discharge_and_look_back(self):
        app = Hospital(Records(), example=True)
        async with app.run_test(size=(110, 40)) as pilot:
            await self.start(pilot)
            await pilot.press('d', 'enter')
            await pilot.pause()
            self.assertEqual(len(app.records.patients()), 6)
            await pilot.press('v')
            await pilot.pause()
            self.assertEqual(app.screen.query_one('#patients-table', DataTable).row_count, 1)

    async def test_every_tab_opens(self):
        app = Hospital(Records(), example=True)
        async with app.run_test(size=(110, 40)) as pilot:
            await self.start(pilot)
            for key, tab in (('2', 'doctors'), ('3', 'appointments'), ('4', 'reports'), ('1', 'patients')):
                await pilot.press(key)
                await pilot.pause()
                self.assertEqual(app.screen.query_one(TabbedContent).active, tab)
