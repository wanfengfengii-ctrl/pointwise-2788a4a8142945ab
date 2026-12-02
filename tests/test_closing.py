from tests.support import StudioTests, span


class ClosingTests(StudioTests):
    def setUp(self):
        super().setUp()
        self.open_studio()

    def test_v7_book_uses_actual_delivery_order_and_survives_reopen(self):
        self.b('/cue', round_id='R', cue_id='A')
        self.sample(['甲'])
        self.sample(['乙'], cue_id='B')
        first, second = self.offer(0, 2)['fragments']
        self.send(second)
        self.send(first)
        original = [self.delivered('a', first), self.delivered('b', second)]
        outcome = self.close_studio()
        self.assertEqual(outcome['status'], 'closed')
        self.reopen()
        book = self.l('/book', book_id=outcome['book_id'])
        self.assertEqual(book['entries'], original)
        self.assertEqual([span(item['fragment']) for item in book['entries']], [[0, 1], [1, 2]])
        self.assertEqual(book['last_open_cue'], {'cue_id': 'B', 'position': 1, 'text': '读下一节'})
        self.assertEqual(book['end'], 2)
        self.assertEqual(self.close_studio(), outcome)
        self.assertEqual(self.close_studio('other')['book_id'], outcome['book_id'])
        self.reject(self.b, '/sample', 'round_sealed', 409, round_id='R', cue_id='B', samples=['不能追加'])

    def test_v7_empty_book_and_unknown_book(self):
        self.reject(self.l, '/book', 'unknown_book', 404, book_id='absent')
        self.cut('stop', 's')
        self.sample(['仅练读'])
        outcome = self.close_studio()
        self.assertEqual(outcome['status'], 'closed')
        book = self.l('/book', book_id=outcome['book_id'])
        self.assertEqual((book['entries'], book['end'], book['last_open_cue']['cue_id']), ([], 1, 'A'))
        self.assertEqual(self.receipts(), [])

    def test_v7_seal_commits_before_lost_reply_and_real_reopen(self):
        self.sample(['尾句'])
        fragment, = self.offer(0, 1)['fragments']
        self.send(fragment)
        receipt = self.delivered('q', fragment)
        self.relay.drop_after.add('/seal')
        self.reject(self.l, '/close', 'service_unavailable', 503, round_id='R', close_id='end')
        self.assertEqual(self.b('/round', round_id='R')['sealed_by'], 'end')
        self.reject(self.l, '/book', 'unknown_book', 404, book_id='book:R')
        self.reject(self.l, '/close-attempt', 'unknown_close', 404, round_id='R', close_id='end')
        self.reopen()
        outcome = self.close_studio()
        self.assertEqual(outcome['status'], 'closed')
        book = self.l('/book', book_id=outcome['book_id'])
        self.assertEqual((book['sealed_by'], book['entries']), ('end', [receipt]))
        self.assertEqual(self.l('/close-attempt', round_id='R', close_id='end'), outcome)

    def test_v8_unoffered_unreceived_and_unclaimed_stay_pending(self):
        self.reject(self.l, '/close', 'unknown_round', 404, round_id='missing', close_id='end')
        self.reject(self.l, '/close-attempt', 'unknown_close', 404, round_id='missing', close_id='end')
        self.sample(['已交前段'])
        first, = self.offer(0, 1)['fragments']
        self.send(first)
        first_receipt = self.delivered('first', first)
        self.sample(['未结末段'])
        for expected in ('unoffered', 'unreceived', 'unclaimed'):
            pending = self.close_studio()
            self.assertEqual(pending['status'], 'pending')
            self.assertEqual(pending['differences'][0]['reason'], expected)
            self.assertEqual(self.l('/close-attempt', round_id='R', close_id='end'), pending)
            self.assertIsNone(self.b('/round', round_id='R')['sealed_by'])
            self.reject(self.l, '/book', 'unknown_book', 404, book_id='book:R')
            if expected == 'unoffered':
                second, = self.offer(1, 2)['fragments']
            elif expected == 'unreceived':
                self.send(second)
        self.assertEqual(self.receipts(), [first_receipt])
        final = self.delivered('last', second)
        outcome = self.close_studio()
        self.assertEqual(self.l('/book', book_id=outcome['book_id'])['entries'], [first_receipt, final])

    def test_v8_source_revision_changes_between_check_and_seal(self):
        initial = self.b('/inventory', round_id='R')
        self.relay.before['/seal'] = lambda: self.b('/cue', round_id='R', cue_id='A')
        stale = self.close_studio()
        self.assertEqual(stale['status'], 'pending')
        self.assertEqual(stale['differences'], [{'reason': 'revision_changed'}])
        self.assertIsNone(self.b('/round', round_id='R')['sealed_by'])
        self.reject(self.l, '/book', 'unknown_book', 404, book_id='book:R')
        self.sample(['新开放讲点'], cue_id='B')
        self.assertEqual(self.close_studio()['differences'][0]['reason'], 'unoffered')
        fragment, = self.offer(0, 1)['fragments']
        self.send(fragment)
        receipt = self.delivered('new', fragment)
        done = self.close_studio()
        book = self.l('/book', book_id=done['book_id'])
        self.assertGreater(book['revision'], initial['revision'])
        self.assertEqual(book['last_open_cue']['cue_id'], 'B')
        self.assertEqual((book['end'], book['entries']), (1, [receipt]))
