import hashlib
import threading
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

from tests.support import StudioTests, span


class LiveTests(StudioTests):
    def setUp(self):
        super().setUp()
        self.open_studio()

    def test_v3_continuous_delivery_and_reopen(self):
        self.sample(['早'])
        self.sample(['请', '坐'])
        first, second = self.offer(0, 3)['fragments']
        self.assertEqual([span(first), span(second)], [[0, 1], [1, 3]])
        self.assertEqual(self.send(first)['status'], 'received')
        self.send(second)
        old = self.delivered('q1', first)
        self.reopen()
        self.assertEqual(self.send(first)['status'], 'delivered')
        self.assertEqual(self.claim('q1'), {'status': 'delivered', 'receipt': old})
        self.assertEqual(self.l('/reclaim', round_id='R', delivery_id=1)['receipt'], old)
        new = self.delivered('q2', second)
        self.assertEqual(new['delivery_id'], 2)
        self.assertEqual(self.claim('q3'), {'status': 'idle'})
        self.assertEqual(self.receipts(), [old, new])

    def test_v3_atomic_input_validation(self):
        first_take = self.sample(['前'])
        for invalid in (['不应写入', 42], ['不应写入', '\ud800'], []):
            self.reject(self.b, '/sample', 'invalid_samples', 400, round_id='R', cue_id='A', samples=invalid)
        self.reject(self.b, '/sample', 'cue_unopened', 409, round_id='R', cue_id='B', samples=['不应写入'])
        raw = self.b('/raw', round_id='R', start=0, stop=10)['frames']
        self.assertEqual(raw, [{'offset': 0, 'take_id': first_take['take_id'], 'text': '前'}])
        take = self.sample(['  '])
        self.assertEqual((take['start'], take['stop']), (1, 2))
        self.assertEqual(self.b('/take', round_id='R', take_id=take['take_id']), take)
        first, second = self.offer(0, 2)['fragments']
        self.assertEqual([first['samples'], second['samples']], [['前'], ['  ']])
        for fragment in (first, second):
            self.send(fragment)
        self.delivered('a', first)
        self.delivered('b', second)

    def test_v3_overlap_and_source_check(self):
        self.sample(['a', 'bc'])
        self.sample(['ab', 'c'])
        first, second = self.offer(0, 4)['fragments']
        self.assertEqual(self.offer(1, 2)['fragments'], [first])
        self.assertEqual(self.offer(1, 3)['fragments'], [first, second])
        self.assertNotEqual(first['source']['sha256'], second['source']['sha256'])
        expected_hash = hashlib.sha256(b'\x00' * 7 + b'\x01a' + b'\x00' * 7 + b'\x02bc').hexdigest()
        self.assertEqual(first['source']['sha256'], expected_hash)
        altered = deepcopy(first)
        altered['samples'] = second['samples']
        self.reject(self.l, '/receive', 'source_mismatch', 409, round_id='R', fragment=altered)
        altered['source']['sha256'] = second['source']['sha256']
        self.reject(self.l, '/receive', 'source_mismatch', 409, round_id='R', fragment=altered)
        moved = deepcopy(first)
        moved['source'].update(start=1, stop=3)
        self.reject(self.l, '/receive', 'source_mismatch', 409, round_id='R', fragment=moved)
        self.assertEqual(self.claim('wait')['reason'], 'unreceived')
        self.assertEqual(self.receipts(), [])
        self.send(first)
        self.send(second)
        self.delivered('wait', first)
        self.delivered('next', second)

    def test_v4_invalid_cut_replay_and_same_offset(self):
        self.sample(['发布'])
        original = self.cut('stop', 's')
        self.assertEqual((original['offset'], original['sequence']), (1, 1))
        self.sample(['私下练读'])
        self.reject(self.b, '/cut', 'illegal_cut', 409, round_id='R', control_id='other', action='stop')
        self.reject(self.b, '/cut', 'control_conflict', 409, round_id='R', control_id='s', action='resume')
        self.reject(self.b, '/cut-result', 'unknown_control', 404, round_id='R', control_id='other')
        self.assertEqual(self.b('/boundaries', round_id='R')['boundaries'], [original])
        resume = self.cut('resume', 'r')
        stop_again = self.cut('stop', 's2')
        resume_again = self.cut('resume', 'r2')
        self.assertEqual([(row['offset'], row['sequence']) for row in (resume, stop_again, resume_again)],
                         [(2, 2), (2, 3), (2, 4)])
        self.assertEqual(self.cut('stop', 's'), original)
        self.assertEqual(self.b('/cut-result', round_id='R', control_id='s'), original)
        self.sample(['复讲'])
        offered = self.offer(0, 3)
        self.assertEqual([span(item) for item in offered['fragments']], [[0, 1], [2, 3]])
        self.assertEqual(offered['gaps'], [{'start': 1, 'stop': 2}])

    def test_v5_same_position_and_local_practice(self):
        self.sample(['请翻页'])
        self.cut('stop', 'pause')
        self.sample(['试一句'])
        self.cut('resume', 'resume')
        self.sample(['请翻页'])
        practice = self.offer(1, 2)
        self.assertEqual(practice, {'status': 'settled', 'fragments': [], 'gaps': [{'start': 1, 'stop': 2}], 'pending': []})
        self.assertEqual([row['text'] for row in self.b('/raw', round_id='R', start=1, stop=2)['frames']], ['试一句'])
        first, second = self.offer(0, 3)['fragments']
        self.assertEqual([first['samples'], second['samples']], [['请翻页'], ['请翻页']])
        self.assertEqual([first['source']['position'], second['source']['position']], [0, 0])
        self.assertNotEqual(first['source']['occurrence_id'], second['source']['occurrence_id'])
        self.send(first)
        original = self.delivered('one', first)
        self.send(first)
        self.send(second)
        later = self.delivered('two', second)
        self.assertEqual([original['delivery_id'], later['delivery_id']], [1, 2])
        self.assertEqual(self.receipts(), [original, later])

    def test_v5_range_intersection_within_one_sample_request(self):
        arrived = threading.Event()
        continue_capture = threading.Event()

        def after_frame(round_id, stop):
            if round_id == 'R' and stop == 2:
                arrived.set()
                if not continue_capture.wait(8):
                    raise RuntimeError('test did not release the microphone frame gate')

        self.after_frame = after_frame
        self.reopen()
        with ThreadPoolExecutor(max_workers=1) as capture:
            job = capture.submit(self.sample, ['请', '翻页', '试', '一句'])
            try:
                self.assertTrue(arrived.wait(5))
                unsettled = self.offer(0, 4)
                self.assertEqual(unsettled['fragments'], [])
                self.assertEqual(unsettled['pending'], [
                    {'start': 0, 'stop': 2, 'reason': 'capture_in_progress'},
                    {'start': 2, 'stop': 4, 'reason': 'not_captured'},
                ])
                self.assertEqual(self.cut('stop', 'cut')['offset'], 2)
                prefix = self.offer(0, 4)
                self.assertEqual(prefix['status'], 'waiting')
                fragment, = prefix['fragments']
                self.assertEqual((span(fragment), fragment['samples']), ([0, 2], ['请', '翻页']))
                self.send(fragment)
                receipt = self.delivered('prefix', fragment)
            finally:
                continue_capture.set()
            take = job.result(timeout=5)
        self.assertEqual((take['start'], take['stop'], take['complete']), (0, 4, True))
        raw = self.b('/raw', round_id='R', start=0, stop=4)['frames']
        self.assertEqual([(row['offset'], row['text']) for row in raw], list(enumerate(['请', '翻页', '试', '一句'])))
        self.assertEqual({row['take_id'] for row in raw}, {take['take_id']})
        after = self.offer(0, 4)
        self.assertEqual(after, {'status': 'settled', 'fragments': [fragment], 'gaps': [{'start': 2, 'stop': 4}], 'pending': []})
        self.assertEqual(self.receipts(), [receipt])

    def test_v6_wait_for_formal_prefix_then_cross_a_proven_gap(self):
        self.b('/cue', round_id='R', cue_id='A')
        self.sample(['开始'])
        self.cut('stop', 's')
        self.sample(['练读'])
        self.cut('resume', 'r')
        self.sample(['继续'], cue_id='B')
        later, = self.offer(2, 3)['fragments']
        self.assertEqual(self.send(later)['status'], 'waiting')
        self.assertEqual(self.claim('q'), {'status': 'waiting', 'offset': 0, 'reason': 'unoffered'})
        self.assertEqual(self.receipts(), [])
        first, = self.offer(0, 1)['fragments']
        self.assertEqual(self.claim('q')['reason'], 'unreceived')
        self.assertEqual(self.receipts(), [])
        ranges = self.b('/inventory', round_id='R')['ranges']
        self.assertEqual(ranges[1], {'start': 1, 'stop': 2, 'kind': 'gap'})
        self.send(first)
        a = self.delivered('q', first)
        b = self.delivered('after', later)
        self.assertEqual([span(item['fragment']) for item in (a, b)], [[0, 1], [2, 3]])
