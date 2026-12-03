import json

from tests.fixtures import FestivalCase


def play_before_page(case):
    beats = [{"index": index, "text": text} for index, text in enumerate("门桥河灯")]
    frozen = case.web("/freeze", session="morning", revision="R1", beats=beats)
    case.web("/premiere", session="morning", frozen_id=frozen["frozen_id"])
    target = case.preview(1, 2)
    issued = case.issue_a()
    permit = {"session": "morning", "permit_id": issued["permit"]["permit_id"]}
    case.assertEqual(case.mobile("/outcome", **permit)["status"], "pending")
    play_args = {**permit, "request_id": "play-a"}
    case.festival.stop_web()
    played = case.festival.drop_after_commit("mobile", "/play", **play_args)
    case.assertEqual(played["status"], "played")
    case.assertEqual(played["receipt"]["beats"], beats[:2])
    case.festival.start()
    case.assertEqual(case.web("/status", session="morning", request_id="send-a")["mobile_status"], "pending")
    return target, play_args, played


def show(result):
    print(json.dumps(result, ensure_ascii=False, sort_keys=True), flush=True)


class BaselineExample(FestivalCase):
    def test_ordinary_publish_after_unreported_play(self):
        target, play_args, played = play_before_page(self)
        result = self.offer(target, "ordinary-bridge")
        self.assertEqual(result["status"], "public")
        self.assertEqual(result["receipt"]["beats"], [{"index": 1, "text": "桥"}])
        self.festival.reopen()
        self.assertEqual(self.web("/public", session="morning", request_id="ordinary-bridge"), result)
        self.assertEqual(self.mobile("/play", **play_args), played)
        self.assertEqual(self.mobile("/playbacks", session="morning")["receipts"], [played["receipt"]])
        show({"ordinary_page": result["receipt"], "unreported_play": played["receipt"]})


class RevealExample(FestivalCase):
    def test_reveal_after_unreported_play(self):
        target, play_args, played = play_before_page(self)
        lookup = {"session": "morning", "request_id": "bridge-page"}
        request = {**lookup, "excerpt_id": target["excerpt_id"]}
        old_book = self.web("/book", session="morning", book_id="before-page")
        published = self.festival.drop_after_commit("web", "/reveal-pages", **request)
        self.assertEqual((published["status"], published["label"]), ("public", "重听"))
        receipt = published["receipt"]
        self.assertEqual(receipt["label"], "重听")
        self.assertEqual(receipt["beats"], [{"index": 1, "text": "桥"}])
        self.assertIn("publication", published)
        self.festival.reopen()
        self.assertEqual(self.web("/reveal-pages", **request), published)
        self.assertEqual(self.web("/reveal-pages/status", **lookup), published)
        self.assertEqual(self.web("/public", **lookup), published)
        self.assertEqual(self.web("/book", session="morning", book_id="before-page"), old_book)
        self.assertIn(receipt, self.web("/book", session="morning", book_id="after-page")["public"])
        self.assertEqual(self.mobile("/play", **play_args), played)
        show({"short_page": receipt, "unreported_play": played["receipt"]})
