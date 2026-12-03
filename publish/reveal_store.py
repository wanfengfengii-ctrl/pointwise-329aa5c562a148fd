import json

from service_support import Problem, canonical


class RevealStore:
    def __init__(self, db):
        self.db = db

    @staticmethod
    def install(db):
        db.executescript('''
            CREATE TABLE IF NOT EXISTS reveal_pages (
                session TEXT PRIMARY KEY NOT NULL,
                request_id TEXT NOT NULL,
                excerpt_id TEXT NOT NULL,
                frozen_id TEXT NOT NULL,
                beat_index INTEGER NOT NULL,
                state TEXT NOT NULL CHECK (state IN ('pending', 'public')),
                result TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS reveal_evidence (
                session TEXT NOT NULL,
                permit_id TEXT NOT NULL,
                terminal TEXT NOT NULL,
                PRIMARY KEY (session, permit_id)
            );
            CREATE TABLE IF NOT EXISTS reveal_holds (
                session TEXT NOT NULL,
                permit_id TEXT NOT NULL,
                request_id TEXT NOT NULL,
                PRIMARY KEY (session, permit_id)
            );
        ''')

    def read_page(self, session):
        row = self.db.execute('SELECT * FROM reveal_pages WHERE session = ?', (session,)).fetchone()
        return self._decode(row)

    def read_page_by_request(self, session, request_id):
        row = self.db.execute('SELECT * FROM reveal_pages WHERE session = ? AND request_id = ?',
                              (session, request_id)).fetchone()
        return self._decode(row)

    @staticmethod
    def _decode(row):
        if row is None:
            return None
        return {
            'session': row['session'], 'request_id': row['request_id'], 'excerpt_id': row['excerpt_id'],
            'frozen_id': row['frozen_id'], 'beat_index': row['beat_index'], 'state': row['state'],
            'result': json.loads(row['result']),
        }

    def insert_pending(self, session, request_id, excerpt_id, frozen_id, beat_index, result):
        self.db.execute('''INSERT INTO reveal_pages
            (session, request_id, excerpt_id, frozen_id, beat_index, state, result)
            VALUES (?, ?, ?, ?, ?, 'pending', ?)''',
                        (session, request_id, excerpt_id, frozen_id, beat_index, canonical(result)))

    def publish(self, session, result):
        cursor = self.db.execute('''UPDATE reveal_pages SET state = 'public', result = ?
            WHERE session = ? AND state = 'pending' ''', (canonical(result), session))
        if cursor.rowcount != 1:
            raise Problem(409, 'reveal_conflict')

    def read_evidence(self, session, permit_id):
        row = self.db.execute('SELECT terminal FROM reveal_evidence WHERE session = ? AND permit_id = ?',
                              (session, permit_id)).fetchone()
        return json.loads(row['terminal']) if row else None

    def write_evidence(self, session, permit_id, terminal):
        self.db.execute('''INSERT INTO reveal_evidence VALUES (?, ?, ?)
            ON CONFLICT (session, permit_id) DO NOTHING''',
                        (session, permit_id, canonical(terminal)))

    def read_hold(self, session, permit_id):
        row = self.db.execute('SELECT request_id FROM reveal_holds WHERE session = ? AND permit_id = ?',
                              (session, permit_id)).fetchone()
        return row['request_id'] if row else None

    def record_hold(self, session, permit_id, request_id):
        self.db.execute('''INSERT INTO reveal_holds VALUES (?, ?, ?)
            ON CONFLICT (session, permit_id) DO NOTHING''', (session, permit_id, request_id))

    def list_holds(self, session):
        rows = self.db.execute('SELECT permit_id, request_id FROM reveal_holds WHERE session = ?', (session,))
        return {row['permit_id']: row['request_id'] for row in rows}
