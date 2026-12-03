import sqlite3

from listen.holds import HoldStore, validate_publication
from listen.local_store import MobileStore
from listen.receipts import make_playback_receipt, played_outcome
from service_support import CommitAndRaise, Pending, Problem, write_transaction


class HeldPending(CommitAndRaise):
    """Raised inside the play transaction so the recorded hold is committed."""

    def forward(self):
        return Pending(self.payload)

    def __init__(self, payload):
        super().__init__('held')
        self.payload = payload


def play(store: MobileStore, session, permit_id, request_id, publication=None, consult=None):
    with write_transaction(store.db):
        receipt = store.read_play_receipt(session, request_id)
        if receipt is not None and receipt.permit_id != permit_id:
            raise Problem(409, 'play_request_conflict')
        record = store.read_record(session, permit_id)
        if receipt is not None:
            return played_outcome(record.permit, receipt)
        if record is None:
            raise Problem(409, 'permit_not_picked_up')
        if record.phase == 'unused':
            raise Problem(409, 'permit_settled_unused')
        if record.phase == 'played':
            raise Problem(409, 'permit_already_played')
        holds = HoldStore(store.db)
        hold = holds.read_hold(session, permit_id)
        if hold is not None:
            if publication is None:
                raise HeldPending({'status': 'pending', 'session': session, 'permit_id': permit_id})
            validate_publication(publication, hold)
            verdict = {'held': False, 'publication': publication}
        else:
            verdict = _consult_issuer(consult, session, permit_id, publication)
        if verdict is not None and verdict.get('held'):
            holds.record_hold(verdict)
            raise HeldPending({'status': 'pending', 'session': session, 'permit_id': permit_id})
        new_receipt = make_playback_receipt(record.permit, record.proof, request_id)
        terminal = store.commit_play(record, new_receipt)
        holds.clear_hold(session, permit_id)
        return terminal


def _consult_issuer(consult, session, permit_id, publication):
    if consult is None:
        return None
    try:
        return consult(session, permit_id, publication)
    except Problem as exc:
        if exc.status == 503:
            return None
        raise
    except sqlite3.OperationalError:
        return None
