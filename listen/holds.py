from service_support import Problem, canonical, identifier


class HoldStore:
    def __init__(self, db):
        self.db = db

    @staticmethod
    def install(db):
        db.execute('''CREATE TABLE IF NOT EXISTS reveal_holds (
            session TEXT NOT NULL, permit_id TEXT NOT NULL, request_id TEXT NOT NULL,
            PRIMARY KEY (session, permit_id)
        )''')

    def read_hold(self, session, permit_id):
        row = self.db.execute('SELECT * FROM reveal_holds WHERE session = ? AND permit_id = ?',
                              (session, permit_id)).fetchone()
        if row is None:
            return None
        return {'session': row['session'], 'permit_id': row['permit_id'], 'request_id': row['request_id']}

    def record_hold(self, verdict):
        session = identifier(verdict.get('session'), 'session')
        permit_id = identifier(verdict.get('permit_id'), 'permit_id')
        request_id = identifier(verdict.get('request_id'), 'request_id')
        self.db.execute('''INSERT INTO reveal_holds VALUES (?, ?, ?)
            ON CONFLICT (session, permit_id) DO NOTHING''', (session, permit_id, request_id))

    def clear_hold(self, session, permit_id):
        self.db.execute('DELETE FROM reveal_holds WHERE session = ? AND permit_id = ?', (session, permit_id))


def validate_publication(publication, hold):
    expected_keys = {'session', 'request_id', 'excerpt_id', 'frozen_id',
                     'beat_index', 'receipt_id', 'label'}
    if not isinstance(publication, dict) or set(publication) != expected_keys:
        raise Problem(409, 'publication_conflict')
    if publication.get('session') != hold['session'] or publication.get('request_id') != hold['request_id']:
        raise Problem(409, 'publication_conflict')
    if publication.get('label') not in ('首揭', '重听'):
        raise Problem(409, 'publication_conflict')
    if type(publication.get('beat_index')) is not int:
        raise Problem(409, 'publication_conflict')
    for field in ('excerpt_id', 'frozen_id', 'receipt_id'):
        identifier(publication.get(field), field)
    return publication
