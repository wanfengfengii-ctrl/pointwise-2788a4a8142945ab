import json

from tests.support import StudioTests, example, span


class WorkshopTests(StudioTests):
    def test_workshop(self):
        data = example('workshop.json')
        round_id = data['round_id']
        self.open_studio(round_id)
        self.assertEqual(self.b('/cue', round_id=round_id, cue_id=data['cue_id'])['text'], '请翻页')
        self.sample(data['first'], data['cue_id'], round_id)
        stopped = self.cut('stop', data['stop_id'], round_id)
        self.sample(data['practice'], data['cue_id'], round_id)
        resumed = self.cut('resume', data['resume_id'], round_id)
        self.sample(data['second'], data['cue_id'], round_id)
        self.assertEqual((stopped['offset'], resumed['offset']), (2, 4))
        offer = self.offer(*data['window'], round_id)
        self.assertEqual(offer['status'], 'settled')
        first, second = offer['fragments']
        gap, = offer['gaps']
        actual = {
            'ranges': [span(item) for item in offer['fragments']],
            'phrases': [''.join(item['samples']) for item in offer['fragments']],
            'practice_gap': [gap['start'], gap['stop']],
        }
        self.assertEqual(actual, data['expected'])
        self.assertEqual(self.send(second, round_id)['status'], 'waiting')
        self.assertEqual(self.claim('first', round_id)['status'], 'waiting')
        self.send(first, round_id)
        receipts = [self.claim('first', round_id)['receipt'], self.claim('second', round_id)['receipt']]
        self.assertEqual([receipt['fragment'] for receipt in receipts], [first, second])
        self.assertNotEqual(first['source']['occurrence_id'], second['source']['occurrence_id'])
        outcome = self.close_studio(round_id=round_id)
        self.reopen()
        book = self.l('/book', book_id=outcome['book_id'])
        self.assertEqual(book['entries'], receipts)
        downstream = {
            'ranges': [span(entry['fragment']) for entry in book['entries']],
            'phrases': [''.join(entry['fragment']['samples']) for entry in book['entries']],
            'delivery_ids': [entry['delivery_id'] for entry in book['entries']],
        }
        self.assertEqual(downstream, data['downstream_expected'])
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'v5',
            'input': {'round': round_id, 'cue': data['cue_id'], 'first': data['first'],
                      'practice': data['practice'], 'second': data['second'], 'window': data['window'],
                      'cuts': [stopped['offset'], resumed['offset']]},
            'expected': data['expected'], 'actual': actual,
            'downstream_expected': data['downstream_expected'], 'downstream_actual': downstream,
            'code_paths': ['booth/boundaries.py', 'release/eligibility.py', 'release/dispatch.py',
                           'listening/sequence.py', 'listening/claims.py', 'closing/books.py'],
            'oracle': '按剧本逐帧编号。0、1 在停讲前，2、3 练读，4、5 复讲。两次成功首领依次使用交付号 1 和 2。',
        }, ensure_ascii=False, sort_keys=True))
