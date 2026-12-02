import json
import unittest
from contextlib import closing
from sqlite3 import connect

from booth.http import LocalServer
from listening.http import post_json, serve_listening
from tests.support import RelayHandler, StudioTests, example


class TakeoverFixture(StudioTests):
    def setUp(self):
        super().setUp()
        self.standby_path = self.listening_path.with_name("standby.sqlite")

    def stage_pair(self, **open_options):
        sheet = example("sheet.json")
        self.b("/load", **sheet)
        self.b("/open", round_id="R", sheet_id=sheet["sheet_id"], **open_options)
        self.sample(["甲"])
        self.sample(["乙"])
        return self.offer(0, 2)["fragments"]

    def save_backup(self):
        with closing(connect(self.listening_path)) as live, closing(connect(self.standby_path)) as backup:
            live.backup(backup)

    def start_standby(self, factory=serve_listening, desk_id=None):
        if desk_id is None:
            return self.launch(factory(self.standby_path, 0, self.relay.server_port))
        return self.launch(factory(self.standby_path, 0, self.relay.server_port, desk_id=desk_id))

    def relay_for(self, server):
        relay = LocalServer(0, RelayHandler)
        relay.target = server.server_port
        relay.before = {}
        relay.drop_after = set()
        return self.launch(relay)

    def stop_one(self, server):
        running = next(item for item in self.services if item[0] is server)
        self.services.remove(running)
        server.shutdown()
        server.server_close()
        running[1].join()


class OrdinaryBackupWalkthrough(TakeoverFixture):
    def test_ordinary_round_from_older_backup(self):
        first, second = self.stage_pair()
        self.send(first)
        self.send(second)
        self.save_backup()

        relay = self.relay_for(self.listener)
        relay.drop_after.add("/claim")

        def call_old(path, **body):
            return post_json(relay.server_port, path, **body)

        self.reject(call_old, "/claim", "service_unavailable", 503, round_id="R", claim_id="Q")
        old_receipt = self.l("/reclaim", round_id="R", delivery_id=1)["receipt"]
        self.assertEqual(old_receipt["claim_id"], "Q")
        self.assertEqual(old_receipt["fragment"], first)
        self.stop_one(self.listener)
        standby = self.start_standby()

        self.assertEqual(post_json(standby.server_port, "/deliveries", round_id="R")["receipts"], [])
        first_on_copy = post_json(standby.server_port, "/claim", round_id="R", claim_id="N")["receipt"]
        second_on_copy = post_json(standby.server_port, "/claim", round_id="R", claim_id="Q")["receipt"]
        received = [first_on_copy, second_on_copy]
        self.assertEqual([row["claim_id"] for row in received], ["N", "Q"])
        self.assertEqual([row["delivery_id"] for row in received], [1, 2])
        self.assertEqual([row["fragment"] for row in received], [first, second])
        result = post_json(standby.server_port, "/close", round_id="R", close_id="C")
        book = post_json(standby.server_port, "/book", book_id=result["book_id"])
        self.assertEqual(book["entries"], received)
        print("ORDINARY_BACKUP " + json.dumps({"original": old_receipt, "copy": book["entries"]}, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main(verbosity=2)
