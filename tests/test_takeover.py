import json
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from examples.takeover_fixture import TakeoverFixture
from listening.http import post_json
from tests.support import example


def post_raw(port, path, **body):
    request = Request(
        f'http://127.0.0.1:{port}{path}', data=json.dumps(body).encode('ascii'),
        headers={'Content-Type': 'application/json'}, method='POST',
    )
    client = build_opener(ProxyHandler({}))
    try:
        with client.open(request, timeout=10) as reply:
            return reply.status, json.load(reply)
    except HTTPError as exc:
        with exc:
            return exc.code, json.load(exc)


class TakeoverTests(TakeoverFixture):
    desk_id = 'desk-a'

    def standby(self):
        return self.start_standby(desk_id='desk-b')

    def takeover(self, server, takeover_id='T', from_desk='desk-a', to_desk='desk-b', round_id='R'):
        return post_json(
            server.server_port, '/takeover', round_id=round_id, takeover_id=takeover_id,
            from_desk=from_desk, to_desk=to_desk,
        )

    def test_takeover_restores_established_first_claim(self):
        first, second = self.stage_pair(initial_desk='desk-a')
        self.send(first)
        self.send(second)
        self.save_backup()
        q_receipt = self.claim('Q')['receipt']
        self.assertEqual((q_receipt['delivery_id'], q_receipt['fragment']), (1, first))
        self.stop_one(self.listener)
        standby = self.standby()

        result = self.takeover(standby)
        self.assertEqual(result, {
            'round_id': 'R', 'takeover_id': 'T', 'status': 'completed',
            'active_desk': 'desk-b', 'restored_through': 1,
        })
        n_receipt = post_json(standby.server_port, '/claim', round_id='R', claim_id='N')['receipt']
        self.assertEqual((n_receipt['delivery_id'], n_receipt['fragment']), (2, second))
        self.assertEqual(post_json(standby.server_port, '/claim', round_id='R', claim_id='Q')['receipt'], q_receipt)
        self.assertEqual(post_json(standby.server_port, '/reclaim', round_id='R', delivery_id=1)['receipt'], q_receipt)
        outcome = post_json(standby.server_port, '/close', round_id='R', close_id='C')
        self.assertEqual(outcome['status'], 'closed')
        book = post_json(standby.server_port, '/book', book_id=outcome['book_id'])
        self.assertEqual(book['entries'], [q_receipt, n_receipt])

    def test_unclaimed_piece_missing_from_backup_is_received_again(self):
        first, second = self.stage_pair(initial_desk='desk-a')
        self.send(first)
        self.save_backup()
        self.claim('Q')
        self.stop_one(self.listener)
        standby = self.standby()

        self.assertEqual(self.takeover(standby)['restored_through'], 1)
        waiting = post_json(standby.server_port, '/claim', round_id='R', claim_id='N')
        self.assertEqual((waiting['status'], waiting['reason']), ('waiting', 'unreceived'))
        post_json(standby.server_port, '/receive', round_id='R', fragment=second)
        n_receipt = post_json(standby.server_port, '/claim', round_id='R', claim_id='N')['receipt']
        self.assertEqual((n_receipt['delivery_id'], n_receipt['fragment']), (2, second))
        again = post_json(standby.server_port, '/claim', round_id='R', claim_id='N')['receipt']
        self.assertEqual(again, n_receipt)
        receipts = post_json(standby.server_port, '/deliveries', round_id='R')['receipts']
        self.assertEqual([row['delivery_id'] for row in receipts], [1, 2])

    def test_late_old_desk_claim_cannot_sign_after_takeover(self):
        first, second = self.stage_pair(initial_desk='desk-a')
        self.send(first)
        self.send(second)
        self.save_backup()
        self.claim('Q')
        standby = self.standby()
        # The old desk's claim passes its inventory check, then the takeover
        # completes before the claim reaches the shared ledger.
        self.relay.before['/desk-claim'] = lambda: self.takeover(standby)
        self.reject(self.l, '/claim', 'desk_retired', 409, round_id='R', claim_id='late')
        self.assertEqual([row['claim_id'] for row in self.receipts()], ['Q'])
        receipts = post_json(standby.server_port, '/deliveries', round_id='R')['receipts']
        self.assertEqual([row['claim_id'] for row in receipts], ['Q'])

    def test_established_claim_with_lost_reply_is_restored(self):
        first, second = self.stage_pair(initial_desk='desk-a')
        self.send(first)
        self.send(second)
        self.save_backup()
        self.relay.drop_after.add('/desk-claim')
        self.reject(self.l, '/claim', 'service_unavailable', 503, round_id='R', claim_id='Q')
        self.assertEqual(self.receipts(), [])
        self.stop_one(self.listener)
        standby = self.standby()

        self.assertEqual(self.takeover(standby)['restored_through'], 1)
        restored = post_json(standby.server_port, '/claim', round_id='R', claim_id='Q')['receipt']
        self.assertEqual((restored['delivery_id'], restored['fragment']), (1, first))

    def test_takeover_pending_until_booth_reachable_then_same_params_complete(self):
        first, second = self.stage_pair(initial_desk='desk-a')
        self.send(first)
        self.send(second)
        self.save_backup()
        self.claim('Q')
        self.stop_one(self.listener)
        standby = self.standby()

        booth_port = self.relay.target
        self.relay.target = 1
        try:
            status, pending = post_raw(
                standby.server_port, '/takeover', round_id='R', takeover_id='T',
                from_desk='desk-a', to_desk='desk-b',
            )
            self.assertEqual(status, 202)
            self.assertEqual(pending, {
                'round_id': 'R', 'takeover_id': 'T', 'status': 'pending',
                'active_desk': None, 'restored_through': 0,
            })
            status, body = post_raw(standby.server_port, '/claim', round_id='R', claim_id='N')
            self.assertEqual((status, body), (202, {'status': 'pending'}))
            status, body = post_raw(standby.server_port, '/close', round_id='R', close_id='C')
            self.assertEqual(status, 202)
            self.assertEqual(body['status'], 'pending')
            self.assertEqual(body['differences'], [{'reason': 'takeover_unverified'}])
            status, again = post_raw(
                standby.server_port, '/takeover', round_id='R', takeover_id='T',
                from_desk='desk-a', to_desk='desk-b',
            )
            self.assertEqual((status, again['status']), (202, 'pending'))
        finally:
            self.relay.target = booth_port

        result = self.takeover(standby)
        self.assertEqual((result['status'], result['restored_through']), ('completed', 1))
        n_receipt = post_json(standby.server_port, '/claim', round_id='R', claim_id='N')['receipt']
        self.assertEqual(n_receipt['delivery_id'], 2)
        outcome = post_json(standby.server_port, '/close', round_id='R', close_id='C')
        self.assertEqual(outcome['status'], 'closed')

    def test_lost_takeover_reply_resubmit_returns_same_frozen_result(self):
        first, second = self.stage_pair(initial_desk='desk-a')
        self.send(first)
        self.send(second)
        self.save_backup()
        self.claim('Q')
        self.stop_one(self.listener)
        standby = self.standby()

        relay = self.relay_for(standby)
        relay.drop_after.add('/takeover')
        self.reject(
            lambda path, **body: post_json(relay.server_port, path, **body),
            '/takeover', 'service_unavailable', 503,
            round_id='R', takeover_id='T', from_desk='desk-a', to_desk='desk-b',
        )
        result = self.takeover(standby)
        self.assertEqual(result, {
            'round_id': 'R', 'takeover_id': 'T', 'status': 'completed',
            'active_desk': 'desk-b', 'restored_through': 1,
        })
        post_json(standby.server_port, '/claim', round_id='R', claim_id='N')
        self.assertEqual(self.takeover(standby), result)

    def test_booth_established_takeover_replayed_to_pending_standby(self):
        first, second = self.stage_pair(initial_desk='desk-a')
        self.send(first)
        self.send(second)
        self.save_backup()
        self.claim('Q')
        self.stop_one(self.listener)
        standby = self.standby()

        # The booth establishes the takeover but the standby never sees the reply.
        self.relay.drop_after.add('/desk-takeover')
        status, pending = post_raw(
            standby.server_port, '/takeover', round_id='R', takeover_id='T',
            from_desk='desk-a', to_desk='desk-b',
        )
        self.assertEqual((status, pending['status']), (202, 'pending'))
        # The standby is the active desk but has not verified the takeover yet.
        status, body = post_raw(standby.server_port, '/claim', round_id='R', claim_id='N')
        self.assertEqual((status, body), (202, {'status': 'pending'}))
        status, body = post_raw(standby.server_port, '/close', round_id='R', close_id='C')
        self.assertEqual((status, body['status']), (202, 'pending'))
        # Resubmitting the same order restores the established deliveries.
        result = self.takeover(standby)
        self.assertEqual((result['status'], result['restored_through']), ('completed', 1))
        n_receipt = post_json(standby.server_port, '/claim', round_id='R', claim_id='N')['receipt']
        self.assertEqual(n_receipt['delivery_id'], 2)

    def test_pending_takeover_survives_standby_restart(self):
        first, second = self.stage_pair(initial_desk='desk-a')
        self.send(first)
        self.send(second)
        self.save_backup()
        self.claim('Q')
        self.stop_one(self.listener)
        standby = self.standby()

        booth_port = self.relay.target
        self.relay.target = 1
        try:
            status, _ = post_raw(
                standby.server_port, '/takeover', round_id='R', takeover_id='T',
                from_desk='desk-a', to_desk='desk-b',
            )
            self.assertEqual(status, 202)
            self.stop_one(standby)
            standby = self.standby()
            status, _ = post_raw(
                standby.server_port, '/takeover', round_id='R', takeover_id='T',
                from_desk='desk-a', to_desk='desk-b',
            )
            self.assertEqual(status, 202)
        finally:
            self.relay.target = booth_port
        result = self.takeover(standby)
        self.assertEqual((result['status'], result['restored_through']), ('completed', 1))

    def test_takeover_restores_multiple_established_claims(self):
        first, second = self.stage_pair(initial_desk='desk-a')
        self.send(first)
        self.send(second)
        self.claim('Q')
        self.claim('N')
        self.save_backup()
        self.stop_one(self.listener)
        standby = self.standby()

        result = self.takeover(standby)
        self.assertEqual(result['restored_through'], 2)
        receipts = post_json(standby.server_port, '/deliveries', round_id='R')['receipts']
        self.assertEqual([row['claim_id'] for row in receipts], ['Q', 'N'])
        self.assertEqual(post_json(standby.server_port, '/claim', round_id='R', claim_id='later')['status'], 'idle')


    def test_takeover_conflicts(self):
        first, second = self.stage_pair(initial_desk='desk-a')
        self.send(first)
        self.send(second)
        self.save_backup()
        standby = self.standby()
        call = lambda path, **body: post_json(standby.server_port, path, **body)

        self.reject(call, '/takeover', 'desk_mismatch', 409,
                    round_id='R', takeover_id='T', from_desk='desk-a', to_desk='desk-c')
        self.reject(call, '/takeover', 'unknown_round', 404,
                    round_id='missing', takeover_id='T', from_desk='desk-a', to_desk='desk-b')
        self.reject(call, '/takeover', 'invalid_input', 400,
                    round_id='R', takeover_id='T', from_desk='desk-a')
        self.reject(call, '/takeover', 'invalid_input', 400,
                    round_id='R', takeover_id='T', from_desk='desk-a', to_desk='  ')

        self.assertEqual(self.takeover(standby)['status'], 'completed')
        self.reject(call, '/takeover', 'takeover_conflict', 409,
                    round_id='R', takeover_id='T', from_desk='desk-b', to_desk='desk-b')
        self.reject(call, '/takeover', 'takeover_conflict', 409,
                    round_id='R', takeover_id='T2', from_desk='desk-a', to_desk='desk-b')

    def test_takeover_on_ordinary_round_conflicts(self):
        self.stage_pair()
        self.save_backup()
        standby = self.standby()
        self.reject(
            lambda path, **body: post_json(standby.server_port, path, **body),
            '/takeover', 'desk_round_disabled', 409,
            round_id='R', takeover_id='T', from_desk='desk-a', to_desk='desk-b',
        )

    def test_takeover_after_seal_conflicts(self):
        first, second = self.stage_pair(initial_desk='desk-a')
        self.send(first)
        self.send(second)
        self.claim('Q')
        self.claim('N')
        self.assertEqual(self.close_studio()['status'], 'closed')
        self.save_backup()
        standby = self.standby()
        self.reject(
            lambda path, **body: post_json(standby.server_port, path, **body),
            '/takeover', 'round_sealed', 409,
            round_id='R', takeover_id='T', from_desk='desk-a', to_desk='desk-b',
        )

    def test_retired_desk_reclaims_but_cannot_claim_or_close(self):
        first, second = self.stage_pair(initial_desk='desk-a')
        self.send(first)
        self.send(second)
        self.save_backup()
        q_receipt = self.claim('Q')['receipt']
        standby = self.standby()
        self.assertEqual(self.takeover(standby)['status'], 'completed')

        self.assertEqual(self.claim('Q')['receipt'], q_receipt)
        self.assertEqual(self.l('/reclaim', round_id='R', delivery_id=1)['receipt'], q_receipt)
        self.reject(self.l, '/claim', 'desk_retired', 409, round_id='R', claim_id='new')
        self.reject(self.l, '/close', 'desk_retired', 409, round_id='R', close_id='C')

    def test_stored_receipts_reclaimable_while_booth_unreachable(self):
        first, second = self.stage_pair(initial_desk='desk-a')
        self.send(first)
        self.send(second)
        self.save_backup()
        self.claim('Q')
        self.stop_one(self.listener)
        standby = self.standby()
        self.assertEqual(self.takeover(standby)['restored_through'], 1)

        booth_port = self.relay.target
        self.relay.target = 1
        try:
            receipt = post_json(standby.server_port, '/claim', round_id='R', claim_id='Q')['receipt']
            self.assertEqual(receipt['claim_id'], 'Q')
            receipt = post_json(standby.server_port, '/reclaim', round_id='R', delivery_id=1)['receipt']
            self.assertEqual(receipt['claim_id'], 'Q')
            self.assertEqual(len(post_json(standby.server_port, '/deliveries', round_id='R')['receipts']), 1)
            self.reject(
                lambda path, **body: post_json(standby.server_port, path, **body),
                '/claim', 'service_unavailable', 503, round_id='R', claim_id='N',
            )
        finally:
            self.relay.target = booth_port

    def test_open_replays_original_desk_setting(self):
        sheet = example('sheet.json')
        self.b('/load', **sheet)
        self.b('/open', round_id='R', sheet_id='S', initial_desk='desk-a')
        self.b('/open', round_id='R', sheet_id='S', initial_desk='desk-a')
        self.reject(self.b, '/open', 'round_conflict', 409, round_id='R', sheet_id='S', initial_desk='desk-b')
        self.reject(self.b, '/open', 'round_conflict', 409, round_id='R', sheet_id='S')
        self.b('/open', round_id='P', sheet_id='S')
        self.b('/open', round_id='P', sheet_id='S')
        self.reject(self.b, '/open', 'round_conflict', 409, round_id='P', sheet_id='S', initial_desk='desk-a')
