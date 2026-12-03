from extract.catalog import ExcerptCatalog
from extract.proofs import encode_proof
from extract.ranges import BeatRange
from publish.issue_store import IssueStore
from publish.reveal_store import RevealStore
from reconcile.book_store import BookStore
from recording.premiere_copy import SessionStore
from recording.revisions import RevisionStore
from service_support import Pending, Problem, identifier, stable_id, write_transaction


FIRST_REVEAL = '首揭'
REPEAT_LISTEN = '重听'


class RevealService:
    def __init__(self, db, consult=None):
        self.db = db
        self.sessions = SessionStore(db)
        self.revisions = RevisionStore(db)
        self.issues = IssueStore(db)
        self.store = RevealStore(db)
        self.books = BookStore(db)
        self.consult = consult

    def submit(self, session, request_id, excerpt_id):
        with write_transaction(self.db):
            self.sessions.read_session(session)
            if self.issues.read_offer(session, request_id) is not None:
                raise Problem(409, 'request_id_business_conflict')
            previous = self.store.read_page_by_request(session, request_id)
            if previous is not None and previous['excerpt_id'] != excerpt_id:
                raise Problem(409, 'reveal_request_conflict')
            page = self.store.read_page(session)
            if page is not None and page['request_id'] != request_id:
                raise Problem(409, 'reveal_session_taken')
            if page is None:
                page = self._open_page(session, request_id, excerpt_id)
            elif page['state'] == 'public':
                return page['result']
            beat_index = page['beat_index']
            frozen_id = page['frozen_id']
        return self._evaluate(session, request_id, frozen_id, beat_index)

    def status(self, session, request_id):
        with write_transaction(self.db):
            self.sessions.read_session(session)
            if self.issues.read_offer(session, request_id) is not None:
                raise Problem(409, 'request_id_business_conflict')
            page = self.store.read_page_by_request(session, request_id)
            if page is None:
                raise Problem(404, 'reveal_not_found')
            if page['state'] == 'public':
                return page['result']
            result = page['result']
        raise Pending(result)

    def _open_page(self, session, request_id, excerpt_id):
        proof = self._read_single_beat_proof(session, excerpt_id)
        origin = proof.origin
        premiere_frozen = self.issues.read_premiere(session)
        if premiere_frozen is None:
            raise Problem(409, 'reveal_not_premiered')
        if origin.frozen_id != premiere_frozen:
            raise Problem(409, 'wrong_premiere_copy')
        result = {'status': 'pending', 'session': session, 'request_id': request_id}
        self.store.insert_pending(session, request_id, excerpt_id, origin.frozen_id,
                                  origin.span.start, result)
        return self.store.read_page(session)

    def _read_single_beat_proof(self, session, excerpt_id):
        proof = ExcerptCatalog(self.db).read_excerpt(session, excerpt_id)
        if proof.origin.span.length != 1:
            raise Problem(409, 'reveal_single_beat_required')
        return proof

    def _evaluate(self, session, request_id, frozen_id, beat_index):
        self._refresh_evidence(session, frozen_id, beat_index)
        with write_transaction(self.db):
            page = self.store.read_page(session)
            if page is None or page['request_id'] != request_id:
                raise Problem(409, 'reveal_conflict')
            if page['state'] == 'public':
                return page['result']
            label = self._classify(session, frozen_id, beat_index)
            if label is None:
                raise Pending(page['result'])
            return self._publish(page, label)

    def _refresh_evidence(self, session, frozen_id, beat_index):
        candidates = self._overlapping_mobile_offers(session, frozen_id, beat_index)
        for offer in candidates:
            if self._known_terminal(offer) is not None:
                continue
            terminal = self._consult_mobile(session, offer.permit_id)
            if terminal is None:
                continue
            with write_transaction(self.db):
                self.store.write_evidence(session, offer.permit_id, terminal)

    def _consult_mobile(self, session, permit_id):
        if self.consult is None:
            return None
        try:
            outcome = self.consult(session, permit_id)
        except Problem as exc:
            if exc.status == 503:
                return None
            raise
        if outcome.get('status') not in ('played', 'unused'):
            return None
        return outcome

    def _overlapping_mobile_offers(self, session, frozen_id, beat_index):
        rows = self.db.execute('''SELECT * FROM offers
            WHERE session = ? AND frozen_id = ? AND channel = 'mobile'
            ORDER BY request_id''', (session, frozen_id))
        offers = [IssueStore(self.db)._decode(row) for row in rows]
        target = BeatRange(beat_index, beat_index + 1)
        return [offer for offer in offers if offer.span.start <= target.start < offer.span.end]

    def _known_terminal(self, offer):
        cached = self.store.read_evidence(offer.session, offer.permit_id)
        if cached is not None:
            return cached
        if offer.outcome is not None and offer.outcome.get('status') in ('played', 'unused'):
            return offer.outcome
        return None

    def _classify(self, session, frozen_id, beat_index):
        if self._web_already_public(session, frozen_id, beat_index):
            return REPEAT_LISTEN
        holds = self.store.list_holds(session)
        for offer in self._overlapping_mobile_offers(session, frozen_id, beat_index):
            terminal = self._known_terminal(offer)
            if terminal is not None:
                if terminal['status'] == 'played':
                    return REPEAT_LISTEN
                continue
            if offer.permit_id in holds:
                continue
            return None
        return FIRST_REVEAL

    def _web_already_public(self, session, frozen_id, beat_index):
        rows = self.db.execute('''SELECT start, end FROM offers
            WHERE session = ? AND frozen_id = ? AND channel = 'web' AND state = 'public' ''',
                               (session, frozen_id))
        return any(row['start'] <= beat_index < row['end'] for row in rows)

    def _publish(self, page, label):
        session = page['session']
        proof = ExcerptCatalog(self.db).read_excerpt(session, page['excerpt_id'])
        encoded = encode_proof(proof)
        receipt_id = stable_id('r', session, page['request_id'])
        receipt = {**encoded, 'channel': 'web', 'offer_request': page['request_id'],
                   'receipt_id': receipt_id, 'label': label}
        publication = {
            'session': session, 'request_id': page['request_id'],
            'excerpt_id': page['excerpt_id'], 'frozen_id': page['frozen_id'],
            'beat_index': page['beat_index'], 'receipt_id': receipt_id, 'label': label,
        }
        result = {'status': 'public', 'session': session, 'request_id': page['request_id'],
                  'excerpt_id': page['excerpt_id'], 'label': label,
                  'receipt': receipt, 'publication': publication}
        self.store.publish(session, result)
        self.books.record_receipt(session, receipt)
        return result

    def play_check(self, session, permit_id, publication=None):
        with write_transaction(self.db):
            offer = self.issues.read_permit(session, permit_id)
            if offer is None:
                raise Problem(404, 'permit_not_found')
            page = self.store.read_page(session)
            overlapping = page is not None and self._overlaps(page, offer)
            if publication is not None:
                if not overlapping:
                    raise Problem(409, 'publication_conflict')
                self._verify_publication(publication, page, permit_id)
                return {'held': False, 'publication': publication}
            if page is None or page['state'] != 'pending' or not overlapping:
                return {'held': False}
            self.store.record_hold(session, permit_id, page['request_id'])
            verdict = {'held': True, 'session': session, 'permit_id': permit_id,
                       'request_id': page['request_id']}
        raise Pending(verdict)

    @staticmethod
    def _overlaps(page, offer):
        return offer.frozen_id == page['frozen_id'] and offer.span.start <= page['beat_index'] < offer.span.end

    @staticmethod
    def _verify_publication(publication, page, permit_id):
        expected_keys = {'session', 'request_id', 'excerpt_id', 'frozen_id',
                         'beat_index', 'receipt_id', 'label'}
        if not isinstance(publication, dict) or set(publication) != expected_keys:
            raise Problem(409, 'publication_conflict')
        expected = (page['session'], page['request_id'], page['excerpt_id'],
                    page['frozen_id'], page['beat_index'])
        actual = (publication.get('session'), publication.get('request_id'),
                  publication.get('excerpt_id'), publication.get('frozen_id'),
                  publication.get('beat_index'))
        if actual != expected:
            raise Problem(409, 'publication_conflict')
        if publication.get('label') not in (FIRST_REVEAL, REPEAT_LISTEN):
            raise Problem(409, 'publication_conflict')
        identifier(publication.get('receipt_id'), 'receipt_id')
