from tests.fixtures import FestivalCase, scenario


class RevealPageTests(FestivalCase):
    def _premiered(self, session='morning'):
        frozen = self.freezing(session)
        self.web('/premiere', session=session, frozen_id=frozen['frozen_id'])
        return frozen

    def _bridge_page(self, request_id='bridge-page', session='morning'):
        target = self.preview(1, 2, session)
        return target, self.web('/reveal-pages', session=session, request_id=request_id,
                                excerpt_id=target['excerpt_id'])

    def test_first_reveal_when_nothing_delivered(self):
        self._premiered()
        target, page = self._bridge_page()
        self.assertEqual(page['status'], 'public')
        self.assertEqual(page['label'], '首揭')
        self.assertEqual(page['receipt']['beats'], [{'index': 1, 'text': '问候'}])
        self.assertEqual(page['receipt']['label'], '首揭')
        publication = page['publication']
        self.assertEqual(publication['session'], 'morning')
        self.assertEqual(publication['request_id'], 'bridge-page')
        self.assertEqual(publication['excerpt_id'], target['excerpt_id'])
        self.assertEqual(publication['beat_index'], 1)
        self.assertEqual(publication['label'], '首揭')
        self.assertEqual(publication['receipt_id'], page['receipt']['receipt_id'])
        lookup = {'session': 'morning', 'request_id': 'bridge-page'}
        self.assertEqual(self.web('/reveal-pages/status', **lookup), page)
        self.assertEqual(self.web('/public', **lookup), page)
        book = self.web('/book', session='morning', book_id='book')
        self.assertIn(page['receipt'], book['public'])
        scenario('r1', {'deliveries': [], 'beat': 1}, '首揭', page['label'],
                 {'booked': True}, {'booked': page['receipt'] in book['public']},
                 ['publish/reveals.py'], '无任何交付时短页标首揭并入新册')

    def test_repeat_when_web_already_public(self):
        self._premiered()
        ordinary = self.offer(self.preview(0, 2), 'web-a')
        self.assertEqual(ordinary['status'], 'public')
        _, page = self._bridge_page()
        self.assertEqual(page['label'], '重听')
        self.assertEqual(page['receipt']['label'], '重听')
        scenario('r2', {'web_public': [0, 2], 'beat': 1}, '重听', page['label'],
                 '重听', page['receipt']['label'], ['publish/reveals.py'], '普通网页已公开该拍则重听')

    def test_repeat_when_mobile_played_but_reply_lost(self):
        self._premiered()
        issue = self.issue_a()
        permit_id = issue['permit']['permit_id']
        play_args = {'session': 'morning', 'permit_id': permit_id, 'request_id': 'play-a'}
        self.festival.stop_web()
        played = self.festival.drop_after_commit('mobile', '/play', **play_args)
        self.assertEqual(played['status'], 'played')
        self.festival.start()
        _, page = self._bridge_page()
        self.assertEqual(page['label'], '重听')
        scenario('r3', {'mobile_played': [0, 2], 'reported': False, 'beat': 1}, '重听', page['label'],
                 'played', played['status'], ['publish/reveals.py', 'listen/playback.py'],
                 '回包丢失不影响实播成立，短页仍标重听')

    def test_first_reveal_when_mobile_only_settled_unused(self):
        self._premiered()
        issue = self.issue_a()
        settled = self.mobile('/settle', session='morning', permit_id=issue['permit']['permit_id'])
        self.assertEqual(settled['status'], 'unused')
        self.mobile('/report', session='morning', permit_id=issue['permit']['permit_id'])
        _, page = self._bridge_page()
        self.assertEqual(page['label'], '首揭')
        scenario('r4', {'mobile_unused': [0, 2], 'beat': 1}, '首揭', page['label'],
                 'unused', settled['status'], ['publish/reveals.py'], '未播结清不算交付')

    def test_pending_until_outcome_known_then_resolves(self):
        self._premiered()
        issue = self.issue_a()
        target = self.preview(1, 2)
        request = {'session': 'morning', 'request_id': 'bridge-page', 'excerpt_id': target['excerpt_id']}
        pending = self.web('/reveal-pages', **request)
        self.assertEqual(pending, {'status': 'pending', 'session': 'morning', 'request_id': 'bridge-page'})
        self.assertEqual(self.web('/reveal-pages/status', session='morning', request_id='bridge-page'), pending)
        self.check_problem(404, 'public_excerpt_not_found', 'web', '/public',
                           session='morning', request_id='bridge-page')
        # The outstanding permit is settled unused and reported; the page can then be first reveal.
        settled = self.mobile('/settle', session='morning', permit_id=issue['permit']['permit_id'])
        self.assertEqual(settled['status'], 'unused')
        self.mobile('/report', session='morning', permit_id=issue['permit']['permit_id'])
        resolved = self.web('/reveal-pages', **request)
        self.assertEqual((resolved['status'], resolved['label']), ('public', '首揭'))
        self.assertEqual(resolved['receipt']['beats'], [{'index': 1, 'text': '问候'}])
        # A committed mobile play established while the issuer is offline still forces 重听.
        scenario('r5', {'outstanding': [0, 2], 'later': 'unused'}, ['pending', 'public'],
                 [pending['status'], resolved['status']], '首揭', resolved['label'],
                 ['publish/reveals.py'], '失答待核返回202，未播结清后刊首揭')

    def test_validation_and_conflict_errors(self):
        self._premiered()
        target = self.preview(1, 2)
        good = {'session': 'morning', 'request_id': 'bridge-page', 'excerpt_id': target['excerpt_id']}
        # Field errors are 400.
        self.check_problem(400, 'invalid_request_id', 'web', '/reveal-pages',
                           session='morning', request_id='bad id!', excerpt_id=target['excerpt_id'])
        # Unknown session, excerpt or query number are 404.
        self.check_problem(404, 'session_not_found', 'web', '/reveal-pages',
                           session='matinee', request_id='p1', excerpt_id=target['excerpt_id'])
        self.check_problem(404, 'excerpt_not_found', 'web', '/reveal-pages',
                           session='morning', request_id='p1', excerpt_id='x-unknown')
        self.check_problem(404, 'reveal_not_found', 'web', '/reveal-pages/status',
                           session='morning', request_id='missing')
        # An excerpt longer than one beat is rejected.
        wide = self.preview(1, 3)
        self.check_problem(409, 'reveal_single_beat_required', 'web', '/reveal-pages',
                           session='morning', request_id='wide', excerpt_id=wide['excerpt_id'])
        # The session's single page is now opened.
        first = self.web('/reveal-pages', **good)
        self.assertEqual(first['status'], 'public')
        # A second page for the same session is rejected.
        other = self.preview(2, 3)
        self.check_problem(409, 'reveal_session_taken', 'web', '/reveal-pages',
                           session='morning', request_id='second-page', excerpt_id=other['excerpt_id'])
        # Same number with different parameters is a conflict.
        self.check_problem(409, 'reveal_request_conflict', 'web', '/reveal-pages',
                           session='morning', request_id='bridge-page', excerpt_id=other['excerpt_id'])
        # Same number same parameters re-fetches the same result.
        self.assertEqual(self.web('/reveal-pages', **good), first)
        scenario('r6', {}, ['400', '404', '409'], ['400', '404', '409'],
                 'idempotent', self.web('/reveal-pages', **good)['status'],
                 ['publish/reveals.py'], '短页字段、未知件、单拍限制和同号冲突校验')

    def test_requires_premiere_and_designated_copy(self):
        frozen = self.freezing()
        target = self.preview(1, 2)
        self.check_problem(409, 'reveal_not_premiered', 'web', '/reveal-pages',
                           session='morning', request_id='early', excerpt_id=target['excerpt_id'])
        wrong = self.freezing(revision='R2')
        self.check_problem(409, 'wrong_premiere_copy', 'web', '/premiere',
                           session='morning', frozen_id=wrong['frozen_id'])
        self.web('/premiere', session='morning', frozen_id=frozen['frozen_id'])
        page = self.web('/reveal-pages', session='morning', request_id='now', excerpt_id=target['excerpt_id'])
        self.assertEqual(page['label'], '首揭')

    def test_request_id_space_shared_with_offers(self):
        self._premiered()
        target = self.preview(1, 2)
        self.offer(self.preview(0, 1), 'shared-id')
        self.check_problem(409, 'request_id_business_conflict', 'web', '/reveal-pages',
                           session='morning', request_id='shared-id', excerpt_id=target['excerpt_id'])
        self.check_problem(409, 'request_id_business_conflict', 'web', '/reveal-pages/status',
                           session='morning', request_id='shared-id')
        self.web('/reveal-pages', session='morning', request_id='page-id', excerpt_id=target['excerpt_id'])
        self.check_problem(409, 'request_id_business_conflict', 'web', '/offer',
                           session='morning', excerpt_id=target['excerpt_id'], channel='web',
                           request_id='page-id')
        self.check_problem(409, 'request_id_business_conflict', 'web', '/status',
                           session='morning', request_id='page-id')

    def test_held_first_play_resumes_with_publication_offline(self):
        self._premiered()
        a = self.issue_a()
        d = self.offer(self.preview(1, 4), 'send-d', 'mobile')
        self.mobile('/pickup', permit=d['permit'], proof=d['proof'])
        target = self.preview(1, 2)
        request = {'session': 'morning', 'request_id': 'bridge-page', 'excerpt_id': target['excerpt_id']}
        self.assertEqual(self.web('/reveal-pages', **request)['status'], 'pending')
        held = self.mobile('/play', session='morning', permit_id=d['permit']['permit_id'], request_id='play-d')
        self.assertEqual(held, {'status': 'pending', 'session': 'morning',
                                'permit_id': d['permit']['permit_id']})
        # Repeating the held request stays pending and creates no playback receipt.
        self.assertEqual(self.mobile('/play', session='morning', permit_id=d['permit']['permit_id'],
                                     request_id='play-d')['status'], 'pending')
        self.assertEqual(self.mobile('/playbacks', session='morning')['receipts'], [])
        # Unrelated permits keep playing normally.
        unrelated = self.offer(self.preview(2, 3), 'send-u', 'mobile')
        self.mobile('/pickup', permit=unrelated['permit'], proof=unrelated['proof'])
        self.assertEqual(self.mobile('/play', session='morning',
                                     permit_id=unrelated['permit']['permit_id'],
                                     request_id='play-u')['status'], 'played')
        # Settle A unused and report, then publish with the mobile stand offline.
        settled_a = self.mobile('/settle', session='morning', permit_id=a['permit']['permit_id'])
        self.mobile('/report', session='morning', permit_id=a['permit']['permit_id'])
        self.festival.mobile.stop()
        self.festival.mobile = None
        published = self.web('/reveal-pages', **request)
        self.assertEqual(published['label'], '首揭')
        # Reopen restores both databases; resume D while the issuer is stopped.
        self.festival.reopen()
        self.festival.stop_web()
        resumed = self.mobile('/play', session='morning', permit_id=d['permit']['permit_id'],
                              request_id='play-d', publication=published['publication'])
        self.assertEqual(resumed['status'], 'played')
        self.assertEqual([beat['index'] for beat in resumed['receipt']['beats']], [1, 2, 3])
        # Replaying the same play request returns the same committed playback.
        self.assertEqual(self.mobile('/play', session='morning', permit_id=d['permit']['permit_id'],
                                     request_id='play-d', publication=published['publication']), resumed)
        self.assertEqual(settled_a['status'], 'unused')
        scenario('r7', {'held': [1, 4], 'unrelated': [2, 3], 'resume': 'publication'},
                 ['pending', 'played'], [held['status'], resumed['status']],
                 '首揭', published['label'], ['listen/playback.py', 'listen/holds.py', 'publish/reveals.py'],
                 '暂缓的首播凭刊出凭证在发行台停机后续播')

    def test_publication_credential_is_binding(self):
        self._premiered()
        issue = self.issue_a()
        d = self.offer(self.preview(1, 4), 'send-d', 'mobile')
        self.mobile('/pickup', permit=d['permit'], proof=d['proof'])
        # A permit settled unused while the reveal is still pending never becomes a playback.
        other = self.offer(self.preview(1, 3), 'send-e', 'mobile')
        self.mobile('/pickup', permit=other['permit'], proof=other['proof'])
        target = self.preview(1, 2)
        request = {'session': 'morning', 'request_id': 'bridge-page', 'excerpt_id': target['excerpt_id']}
        self.web('/reveal-pages', **request)
        self.assertEqual(self.mobile('/play', session='morning', permit_id=d['permit']['permit_id'],
                                     request_id='play-d')['status'], 'pending')
        self.assertEqual(self.mobile('/play', session='morning', permit_id=other['permit']['permit_id'],
                                     request_id='play-e')['status'], 'pending')
        settled_e = self.mobile('/settle', session='morning', permit_id=other['permit']['permit_id'])
        self.assertEqual(settled_e['status'], 'unused')
        settled_a = self.mobile('/settle', session='morning', permit_id=issue['permit']['permit_id'])
        self.mobile('/report', session='morning', permit_id=issue['permit']['permit_id'])
        published = self.web('/reveal-pages', **request)
        publication = published['publication']
        # A settled-unused permit keeps its original ending even with a valid credential.
        self.check_problem(409, 'permit_settled_unused', 'mobile', '/play', session='morning',
                           permit_id=other['permit']['permit_id'], request_id='play-e',
                           publication=publication)
        # Locally verifiable bindings: a wrong session or wrong request breaks the stored hold.
        foreign = {**publication, 'session': 'evening'}
        self.check_problem(409, 'publication_conflict', 'mobile', '/play', session='morning',
                           permit_id=d['permit']['permit_id'], request_id='play-d', publication=foreign)
        wrong_request = {**publication, 'request_id': 'other-page'}
        self.check_problem(409, 'publication_conflict', 'mobile', '/play', session='morning',
                           permit_id=d['permit']['permit_id'], request_id='play-d', publication=wrong_request)
        malformed = {**publication, 'extra': True}
        self.check_problem(409, 'publication_conflict', 'mobile', '/play', session='morning',
                           permit_id=d['permit']['permit_id'], request_id='play-d', publication=malformed)
        # The issuer validates every credential field on its hold check.
        tampered = {**publication, 'beat_index': 2}
        self.check_problem(409, 'publication_conflict', 'web', '/reveal-holds/play',
                           session='morning', permit_id=d['permit']['permit_id'], publication=tampered)
        self.check_problem(409, 'publication_conflict', 'web', '/reveal-holds/play',
                           session='morning', permit_id=d['permit']['permit_id'], publication=malformed)
        self.check_problem(409, 'publication_conflict', 'web', '/reveal-holds/play',
                           session='morning', permit_id=d['permit']['permit_id'], publication=foreign)

    def test_hold_play_check_route_rules(self):
        self._premiered()
        issue = self.issue_a()
        target = self.preview(1, 2)
        permit_id = issue['permit']['permit_id']
        # Without a pending reveal the check simply says not held, and the play proceeds offline.
        self.festival.stop_web()
        played = self.mobile('/play', session='morning', permit_id=permit_id, request_id='play-a')
        self.assertEqual(played['status'], 'played')
        self.festival.start()
        # Unknown permit on the issuer hold check.
        self.check_problem(404, 'permit_not_found', 'web', '/reveal-holds/play',
                           session='morning', permit_id='m-unknown')
        # A permit not overlapping the reveal beat is never held.
        outside = self.offer(self.preview(3, 4), 'send-f', 'mobile')
        self.mobile('/pickup', permit=outside['permit'], proof=outside['proof'])
        self.web('/reveal-pages', session='morning', request_id='bridge-page',
                 excerpt_id=target['excerpt_id'])
        self.assertEqual(self.web('/reveal-holds/play', session='morning',
                                  permit_id=outside['permit']['permit_id']), {'held': False})
        self.assertEqual(self.mobile('/play', session='morning',
                                     permit_id=outside['permit']['permit_id'],
                                     request_id='play-f')['status'], 'played')

    def test_one_page_per_session_second_session_independent(self):
        self._premiered('morning')
        self._premiered('evening')
        _, morning = self._bridge_page('m-page', 'morning')
        evening_target = self.preview(1, 2, 'evening')
        evening = self.web('/reveal-pages', session='evening', request_id='e-page',
                           excerpt_id=evening_target['excerpt_id'])
        self.assertEqual((morning['label'], evening['label']), ('首揭', '首揭'))
        self.assertNotEqual(morning['receipt']['receipt_id'], evening['receipt']['receipt_id'])
