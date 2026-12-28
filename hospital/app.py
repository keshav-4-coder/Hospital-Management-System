"""The screens. Built with Textual, so they work in any terminal, by keyboard or mouse."""

from datetime import datetime, timedelta

from textual import on
from textual.app import App
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.theme import Theme
from textual.widgets import Button, DataTable, Footer, Input, Label, Select, Static, TabbedContent, TabPane

from .records import Problem, add_example


def when(stamp):
    return f'{datetime.fromisoformat(stamp):%a %d %b, %H:%M}' if stamp else ''


class Form(ModalScreen):
    """Asks some questions, and stays open with the answers until they are accepted."""

    BINDINGS = [('escape', 'dismiss(None)', 'Go back')]

    def __init__(self, title, fields, button, accept, text=''):
        super().__init__()
        self.heading, self.fields, self.button, self.accept, self.text = title, fields, button, accept, text

    def compose(self):
        with VerticalScroll(id='form'):
            yield Label(self.heading, id='title')
            if self.text:
                yield Static(self.text, id='text')
            for name, words, value in self.fields:
                yield Label(words)
                if isinstance(value, tuple):
                    options, chosen = value
                    kept = {} if chosen is None else {'value': chosen}
                    yield Select(options, prompt='Choose one', id=name, **kept)
                else:
                    yield Input(value or '', id=name, password=name.startswith('password'))
            yield Label('', id='wrong')
            with Horizontal(id='buttons'):
                yield Button(self.button, variant='primary', id='go')
                yield Button('Go back', id='back')

    def on_mount(self):
        first = self.query('Input, Select')
        (first.first() if first else self.query_one('#go')).focus()

    @on(Input.Submitted)
    def next_field(self):
        fields = list(self.query('Input, Select'))
        if fields and self.focused is fields[-1]:
            self.go()
        else:
            self.focus_next()

    @on(Button.Pressed, '#go')
    def go(self):
        answers = {}
        for name, words, value in self.fields:
            answers[name] = self.query_one(f'#{name}').value
            if isinstance(value, tuple) and self.query_one(f'#{name}', Select).is_blank():
                self.query_one('#wrong').update(f'Choose: {words.lower()}.')
                return
        try:
            self.dismiss(self.accept(**answers))
        except Problem as problem:
            self.query_one('#wrong').update(str(problem))

    @on(Button.Pressed, '#back')
    def back(self):
        self.dismiss(None)


class Booking(Form):
    """Shows only the times when the doctor and the patient are both free."""

    def __init__(self, records, patient=None):
        tomorrow = str((records.now() + timedelta(days=1)).date())
        people = [(f'{p["first_name"]} {p["surname"]}', p['id']) for p in records.patients()]
        doctors = [(f'Dr {d["name"]}, {d["speciality"]}', d['id']) for d in records.doctors()]
        super().__init__('Book an appointment', [
            ('patient', 'Patient', (people, patient['id'] if patient else None)),
            ('doctor', 'Doctor', (doctors, patient['doctor_id'] if patient else None)),
            ('day', 'Day', tomorrow), ('at', 'Free times', ([], None)),
        ], 'Book it', self.save)
        self.records = records

    def save(self, patient, doctor, day, at):
        self.records.book(patient, doctor, day, at)
        return f'Booked for {when(f"{day.strip()} {at}")}.'

    @on(Select.Changed, '#patient')
    def usual_doctor(self, event):
        if not event.select.is_blank() and (doctor := self.records.patient(event.value)['doctor_id']):
            self.query_one('#doctor', Select).value = doctor

    @on(Select.Changed, '#patient, #doctor')
    @on(Input.Changed, '#day')
    def times(self):
        patient, doctor, at = (self.query_one(f'#{n}', Select) for n in ('patient', 'doctor', 'at'))
        free, wrong = [], ''
        if not patient.is_blank() and not doctor.is_blank():
            try:
                free = self.records.free_times(doctor.value, patient.value, self.query_one('#day').value)
                wrong = '' if free else 'No free times that day. Try another.'
            except Problem as problem:
                wrong = str(problem)
        at.set_options([(t, t) for t in free])
        self.query_one('#wrong').update(wrong)


class SignIn(Screen):
    def compose(self):
        new = self.app.records.is_new()
        with Vertical(id='sign-in'):
            yield Label('Hospital records', id='title')
            yield Static('Choose a username and password for this computer.' if new else 'Sign in to open the records.')
            yield Label('Username')
            yield Input(id='username')
            yield Label('Password')
            yield Input(id='password', password=True)
            yield Label('', id='wrong')
            yield Button('Start' if new else 'Sign in', variant='primary', id='go')

    @on(Input.Submitted, '#username')
    def to_password(self):
        self.query_one('#password').focus()

    @on(Input.Submitted, '#password')
    @on(Button.Pressed)
    def go(self):
        records = self.app.records
        username, password = self.query_one('#username').value, self.query_one('#password').value
        try:
            if records.is_new():
                records.add_staff(username, password)
                if self.app.example:
                    add_example(records)
            else:
                records.sign_in(username, password)
        except Problem as problem:
            self.query_one('#wrong').update(str(problem))
            return
        self.app.switch_screen(Desk())


class Desk(Screen):
    BINDINGS = [
        Binding('n', 'new', 'New'), Binding('e', 'edit', 'Change'), Binding('a', 'give', 'Give a doctor'), Binding('b', 'book', 'Book'),
        Binding('d', 'end', 'Discharge or remove'), Binding('v', 'past', 'Past or current'), Binding('slash', 'search', 'Search'),
        Binding('p', 'password', 'Password'), Binding('q', 'app.quit', 'Quit'),
        Binding('1', "tab('patients')", show=False), Binding('2', "tab('doctors')", show=False),
        Binding('3', "tab('appointments')", show=False), Binding('4', "tab('reports')", show=False),
    ]

    def __init__(self):
        super().__init__()
        self.past = {'patients': False, 'appointments': False}

    @property
    def records(self):
        return self.app.records

    def compose(self):
        with TabbedContent(initial='patients'):
            with TabPane('1 Patients', id='patients'):
                yield Input(placeholder='Search by name, phone, illness or doctor', id='search')
                yield DataTable(id='patients-table', cursor_type='row')
                yield Static(id='detail')
            with TabPane('2 Doctors', id='doctors'):
                yield DataTable(id='doctors-table', cursor_type='row')
            with TabPane('3 Appointments', id='appointments'):
                yield Static(id='which')
                yield DataTable(id='appointments-table', cursor_type='row')
            with TabPane('4 Reports', id='reports'):
                yield VerticalScroll(Static(id='charts'))
        yield Footer()

    def on_mount(self):
        for table, columns in (('patients', ('Name', 'Age', 'Illness', 'Doctor', 'Next appointment')), ('doctors', ('Name', 'Speciality', 'Patients', 'Next appointment')),
                               ('appointments', ('When', 'Patient', 'Doctor', 'Speciality', 'Status'))):
            self.query_one(f'#{table}-table').add_columns(*columns)
        self.refresh_all()
        self.query_one('#patients-table').focus()

    # ---- Showing ----

    def fill(self, name, rows):
        table = self.query_one(f'#{name}-table')
        at = table.cursor_row
        table.clear()
        for key, *cells in rows:
            table.add_row(*(str(c) for c in cells), key=str(key))
        table.move_cursor(row=min(at, max(0, table.row_count - 1)))

    def refresh_all(self):
        records = self.records
        gone = self.past['patients']
        self.fill('patients', [(p['id'], f'{p["surname"]}, {p["first_name"]}', records.age(p['born']), p['illness'], f'Dr {p["doctor"]}' if p['doctor'] else 'No doctor yet',
                                f'Discharged {p["discharged"]}' if gone else when(p['next'])) for p in records.patients(self.query_one('#search').value, gone)])
        self.fill('doctors', [(d['id'], f'Dr {d["name"]}', d['speciality'], d['patients'], when(d['next'])) for d in records.doctors()])
        past = self.past['appointments']
        self.query_one('#which').update('Past appointments. Press V for the ones to come.' if past else 'Appointments to come. Press V for past ones.')
        self.fill('appointments', [(a['id'], when(a['starts']), a['patient'], f'Dr {a["doctor"]}', a['speciality'], 'Cancelled' if a['cancelled'] else 'Done' if past else 'Booked')
                                   for a in records.appointments(past)])
        self.query_one('#charts').update('\n\n'.join(self.chart(*report) for report in records.reports()))
        self.show_detail()

    def chart(self, title, rows):
        peak = max([count for _, count in rows] + [1])
        wide = max([len(name) for name, _ in rows] + [1])
        lines = [f'{name.replace("[", "(").ljust(wide)}  [$primary]{"█" * round(count / peak * 30)}[/] {count}' for name, count in rows]
        return f'[bold]{title}[/]\n' + ('\n'.join(lines) if rows else 'Nothing yet')

    @on(DataTable.RowHighlighted, '#patients-table')
    def show_detail(self):
        patient = self.chosen('patients', quiet=True)
        text = ''
        if patient:
            p = self.records.patient(patient)
            family = [f'{x["first_name"]} {x["surname"]}' for x in self.records.patients() if x['surname'].lower() == p['surname'].lower() and x['address'].lower() == p['address'].lower() and x['id'] != p['id']]
            text = f'{p["first_name"]} {p["surname"]}, born {p["born"]}. Phone {p["phone"]}.\n{p["address"]}. Here since {p["admitted"]}.\nSymptoms: {p["symptoms"]}'
            text += f'\nFamily here too: {", ".join(family)}' if family else ''
        detail = self.query_one('#detail')
        detail.display = bool(text)
        detail.update(text.replace('[', '\\['))

    @on(Input.Changed, '#search')
    def searched(self):
        self.refresh_all()

    @on(Input.Submitted, '#search')
    def search_done(self):
        self.query_one('#patients-table').focus()

    # ---- Doing ----

    @property
    def tab(self):
        return self.query_one(TabbedContent).active

    def chosen(self, name, quiet=False):
        table = self.query_one(f'#{name}-table')
        if table.row_count:
            return int(table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value)
        if not quiet:
            self.notify('There’s nothing to choose here.', severity='warning')
        return None

    def ask(self, form):
        def done(message):
            if message:
                self.refresh_all()
                self.notify(message)
        self.app.push_screen(form, done)

    def confirm(self, title, text, button, action):
        self.ask(Form(title, [], button, action, text))

    def action_tab(self, name):
        self.query_one(TabbedContent).active = name
        if name != 'reports':
            self.query_one(f'#{name}-table').focus()

    def action_search(self):
        self.action_tab('patients')
        self.query_one('#search').focus()

    def action_past(self):
        if self.tab in self.past:
            self.past[self.tab] = not self.past[self.tab]
            self.refresh_all()
            if self.tab == 'patients':
                self.notify('Discharged patients' if self.past['patients'] else 'Patients staying now')

    def action_new(self):
        {'patients': self.patient_form, 'doctors': self.doctor_form, 'appointments': self.action_book}.get(self.tab, lambda: None)()

    def action_edit(self):
        if self.tab in ('patients', 'doctors') and (chosen := self.chosen(self.tab)):
            {'patients': self.patient_form, 'doctors': self.doctor_form}[self.tab](chosen)

    def patient_form(self, patient_id=None):
        p = self.records.patient(patient_id) if patient_id else {}
        fields = [(key, words, p[key] if p else '') for key, words in (
            ('first_name', 'First name'), ('surname', 'Surname'), ('born', 'Date of birth, like 1998-04-23'), ('phone', 'Phone'),
            ('address', 'Address'), ('symptoms', 'Symptoms'), ('illness', 'Illness, or “Not known yet”'))]

        def save(**answers):
            self.records.save_patient(**answers, patient_id=patient_id)
            return f'{answers["first_name"]} saved.'
        self.ask(Form('Change this patient' if p else 'New patient', fields, 'Save patient', save))

    def doctor_form(self, doctor_id=None):
        d = self.records.doctor(doctor_id) if doctor_id else {'name': '', 'speciality': ''}

        def save(name, speciality):
            self.records.save_doctor(name, speciality, doctor_id)
            return f'{name} saved.'
        self.ask(Form('Change this doctor' if doctor_id else 'New doctor', [('name', 'Name', d['name']), ('speciality', 'Speciality', d['speciality'])], 'Save doctor', save))

    def action_give(self):
        if self.tab != 'patients' or not (patient := self.chosen('patients')):
            return
        p = self.records.patient(patient)

        def save(doctor):
            self.records.give_doctor(patient, doctor)
            return f'{p["first_name"]} now has Dr {self.records.doctor(doctor)["name"]}.'
        doctors = [(f'Dr {d["name"]}, {d["speciality"]}, {d["patients"]} patients', d['id']) for d in self.records.doctors()]
        self.ask(Form(f'A doctor for {p["first_name"]} {p["surname"]}', [('doctor', 'Doctor', (doctors, None))], 'Save', save, f'Symptoms: {p["symptoms"]}'.replace('[', '\\[')))

    def action_book(self):
        patient = self.chosen('patients', quiet=True) if self.tab == 'patients' and not self.past['patients'] else None
        self.ask(Booking(self.records, self.records.patient(patient) if patient else None))

    def action_end(self):
        if self.tab not in ('patients', 'doctors', 'appointments') or not (chosen := self.chosen(self.tab)):
            return
        records = self.records
        if self.tab == 'patients':
            p = records.patient(chosen)
            name = f'{p["first_name"]} {p["surname"]}'
            if p['discharged']:
                def back():
                    records.readmit(chosen)
                    return f'{name} is a patient again.'
                self.confirm(f'Admit {name} again?', 'Their old details are kept.', 'Admit', back)
            else:
                def out():
                    planned = records.discharge(chosen)
                    return f'{name} discharged.' + (f' {planned} appointment{"s" * (planned > 1)} cancelled.' if planned else '')
                self.confirm(f'Discharge {name}?', 'Appointments still to come will be cancelled.', 'Discharge', out)
        elif self.tab == 'doctors':
            name = records.doctor(chosen)['name']

            def remove():
                records.remove_doctor(chosen)
                return f'Dr {name} removed.'
            self.confirm(f'Remove Dr {name}?', 'Past appointments are kept.', 'Remove', remove)
        else:
            def cancel():
                records.cancel(chosen)
                return 'Appointment cancelled.'
            self.confirm('Cancel this appointment?', 'The time will be free for someone else.', 'Cancel appointment', cancel)

    def action_password(self):
        def save(username, password, password_again):
            if password != password_again:
                raise Problem('The two passwords are different.')
            self.records.add_staff(username, password)
            return f'{username} can sign in with the new password.'
        self.ask(Form('Add or change a sign-in', [('username', 'Username', ''), ('password', 'New password', ''), ('password_again', 'The same again', '')], 'Save', save))


class Hospital(App):
    TITLE = 'Hospital records'
    ENABLE_COMMAND_PALETTE = False
    CSS = """
    Screen { background: $background; }
    SignIn { align: center middle; }
    #sign-in { width: 56; height: auto; padding: 1 3; background: $surface; border-left: thick $primary; }
    #sign-in Button { margin-top: 1; }
    #title { text-style: bold; color: $primary; margin-bottom: 1; }
    Form { align: center middle; background: $foreground 40%; }
    #form { width: 72; height: auto; max-height: 92%; padding: 1 3; background: $surface; border-left: thick $primary; }
    #text { margin-bottom: 1; }
    #wrong { color: $error; text-style: bold; height: auto; width: 100%; }
    #buttons { height: auto; }
    Button { margin-right: 2; }
    TabbedContent { height: 1fr; }
    TabPane { padding: 1 2; }
    DataTable { height: 1fr; background: $background; }
    DataTable > .datatable--header { background: $background; color: $primary; text-style: bold; }
    #search { margin-bottom: 1; }
    #detail { padding: 1 2; background: $surface; border-left: thick $primary; height: auto; }
    #which { margin-bottom: 1; }
    """

    def __init__(self, records, example=False):
        super().__init__()
        self.records, self.example = records, example
        # The green of hospital scrubs on clean white
        self.register_theme(Theme('scrubs', primary='#00695c', secondary='#00695c', accent='#00695c', foreground='#13211e', background='#ffffff',
                                  surface='#e6f1ee', panel='#d3e6e1', error='#b3261e', warning='#8a5a00', success='#00695c', dark=False,
                                  variables={'block-cursor-background': '#00695c', 'block-cursor-foreground': '#ffffff', 'footer-key-foreground': '#00695c'}))
        self.theme = 'scrubs'

    def on_mount(self):
        self.push_screen(SignIn())
