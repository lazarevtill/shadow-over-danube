import tempfile
import unittest
from pathlib import Path

from store import Links, reply_target

MASTERS = -1001234567890
OTHER_GROUP = -1009999999999
ANNA, BORIS = 111, 222


class ReplyRoutingTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "links.sqlite3"
        self.links = Links(self.path)
        # What the bot posted into the masters group for each player.
        self.links.add(MASTERS, 10, ANNA)  # her /start
        self.links.add(MASTERS, 11, ANNA)  # sender line
        self.links.add(MASTERS, 12, ANNA)  # copy of her sticker
        self.links.add(MASTERS, 13, BORIS)  # his text message

    def tearDown(self):
        self.links.db.close()
        self.dir.cleanup()

    def test_reply_goes_to_the_player_who_wrote(self):
        for message_id in (10, 11, 12):
            self.assertEqual(reply_target(self.links, MASTERS, MASTERS, message_id), ANNA)
        self.assertEqual(reply_target(self.links, MASTERS, MASTERS, 13), BORIS)

    def test_reply_to_other_message_goes_nowhere(self):
        self.assertIsNone(reply_target(self.links, MASTERS, MASTERS, 14))

    def test_message_without_reply_goes_nowhere(self):
        self.assertIsNone(reply_target(self.links, MASTERS, MASTERS, None))

    def test_other_group_goes_nowhere_even_with_same_message_id(self):
        self.assertIsNone(reply_target(self.links, OTHER_GROUP, MASTERS, 13))

    def test_new_masters_group_does_not_inherit_old_links(self):
        self.assertIsNone(reply_target(self.links, OTHER_GROUP, OTHER_GROUP, 13))

    def test_no_masters_group_configured_goes_nowhere(self):
        self.assertIsNone(reply_target(self.links, MASTERS, None, 13))

    def test_links_survive_restart(self):
        self.links.db.close()
        self.links = Links(self.path)
        self.assertEqual(reply_target(self.links, MASTERS, MASTERS, 13), BORIS)


if __name__ == "__main__":
    unittest.main()
