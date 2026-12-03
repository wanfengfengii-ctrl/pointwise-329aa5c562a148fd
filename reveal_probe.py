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


class RevealSuspensionExample(FestivalCase):
    def _prepare(self):
        beats = [{"index": index, "text": text} for index, text in enumerate("门桥河灯")]
        frozen = self.web("/freeze", session="morning", revision="R1", beats=beats)
        self.web("/premiere", session="morning", frozen_id=frozen["frozen_id"])
        target = self.preview(1, 2)
        return target

    def test_first_reveal_with_held_permit_and_offline_resume(self):
        target = self._prepare()
        a = self.issue_a()
        a_permit = a["permit"]["permit_id"]
        d = self.offer(self.preview(1, 4), "send-d", "mobile")
        self.assertEqual(d["status"], "issued")
        self.mobile("/pickup", permit=d["permit"], proof=d["proof"])
        lookup = {"session": "morning", "request_id": "bridge-page"}
        request = {**lookup, "excerpt_id": target["excerpt_id"]}
        first_pending = self.web("/reveal-pages", **request)
        self.assertEqual(first_pending, {"status": "pending", **lookup})
        # The newly picked-up overlapping permit D has its first play held.
        held = self.mobile("/play", session="morning", permit_id=d["permit"]["permit_id"], request_id="play-d")
        self.assertEqual(held, {"status": "pending", "session": "morning", "permit_id": d["permit"]["permit_id"]})
        self.assertEqual(self.web("/reveal-pages", **request), first_pending)
        # Permit A is settled unused and reported; an unrelated permit still plays.
        unrelated = self.offer(self.preview(2, 3), "send-u", "mobile")
        self.mobile("/pickup", permit=unrelated["permit"], proof=unrelated["proof"])
        unrelated_play = self.mobile("/play", session="morning", permit_id=unrelated["permit"]["permit_id"],
                                     request_id="play-u")
        self.assertEqual(unrelated_play["status"], "played")
        a_settled = self.mobile("/settle", session="morning", permit_id=a_permit)
        self.assertEqual(a_settled["status"], "unused")
        self.assertEqual(self.mobile("/report", session="morning", permit_id=a_permit)["outcome"], a_settled)
        # The issuer can publish even while the mobile stand is stopped.
        self.festival.mobile.stop()
        self.festival.mobile = None
        published = self.web("/reveal-pages", **request)
        self.assertEqual((published["status"], published["label"]), ("public", "首揭"))
        self.assertEqual(published["receipt"]["beats"], [{"index": 1, "text": "桥"}])
        # A dropped publication reply is recoverable from the reopened issuer database.
        self.festival.reopen()
        self.assertEqual(self.web("/reveal-pages", **request), published)
        self.assertEqual(self.web("/reveal-pages/status", **lookup), published)
        self.assertEqual(self.web("/public", **lookup), published)
        # The held permit resumes its first play with the publication while the issuer is stopped.
        self.festival.stop_web()
        resumed = self.mobile("/play", session="morning",
                              permit_id=d["permit"]["permit_id"], request_id="play-d",
                              publication=published["publication"])
        self.assertEqual(resumed["status"], "played")
        self.assertEqual([beat["index"] for beat in resumed["receipt"]["beats"]], [1, 2, 3])
        show({"short_page": published["receipt"], "resumed_play": resumed["receipt"]})

    def test_held_permit_settled_unused_rejects_publication(self):
        target = self._prepare()
        a = self.issue_a()
        d = self.offer(self.preview(1, 4), "send-d", "mobile")
        self.mobile("/pickup", permit=d["permit"], proof=d["proof"])
        request = {"session": "morning", "request_id": "bridge-page", "excerpt_id": target["excerpt_id"]}
        self.assertEqual(self.web("/reveal-pages", **request)["status"], "pending")
        held = self.mobile("/play", session="morning", permit_id=d["permit"]["permit_id"], request_id="play-d")
        self.assertEqual(held["status"], "pending")
        settled_d = self.mobile("/settle", session="morning", permit_id=d["permit"]["permit_id"])
        self.assertEqual(settled_d["status"], "unused")
        settled_a = self.mobile("/settle", session="morning", permit_id=a["permit"]["permit_id"])
        self.assertEqual(settled_a["status"], "unused")
        self.mobile("/report", session="morning", permit_id=a["permit"]["permit_id"])
        published = self.web("/reveal-pages", **request)
        self.assertEqual(published["label"], "首揭")
        self.check_problem(409, "permit_settled_unused", "mobile", "/play", session="morning",
                           permit_id=d["permit"]["permit_id"], request_id="play-d",
                           publication=published["publication"])
        show({"short_page": published["receipt"], "settled_permit": settled_d["permit"]["permit_id"]})
