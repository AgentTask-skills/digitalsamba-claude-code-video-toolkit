"""The video-story skill: story_check.py (the checker) and review_page.py (the page a viewer watches)."""
import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / ".claude" / "skills" / "video-story" / "story_check.py"
spec = importlib.util.spec_from_file_location("story_check", TOOL)
sys.dont_write_bytecode = True
sc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sc)


def story(**top):
    """Two shots, one speaker, four seconds of voice in six seconds. Clean."""
    d = {"title": "T", "seconds": 6, "wpm": 120, "lead": "lee", "factual": False,
         "cast": [{"id": "lee", "introduced": "1"}],
         "returns": [{"thing": "light", "shots": ["1", "2"], "changed": "off to on"}],
         "scenes": [{"id": "A", "name": "Switch", "join": "start", "lead_does": "switches on",
                     "lines": [{"id": "a", "speaker": "lee", "text": "First, find the switch."},
                               {"id": "b", "speaker": "lee", "text": "Now turn it on."}],
                     "shots": [{"id": "1", "seconds": 3, "see": "Off", "cast": ["lee"], "lines": ["a"]},
                               {"id": "2", "seconds": 3, "see": "On", "cast": ["lee"], "lines": ["b"]}]}]}
    d.update(top)
    return copy.deepcopy(d)


class Base(unittest.TestCase):
    def errors(self, d, part=""):
        r = sc.check(d)
        self.assertTrue(any(part in e for e in r.errors), (part, r.errors))
        return r

    def warns(self, d, part):
        r = sc.check(d)
        self.assertEqual(r.errors, [])
        self.assertTrue(any(part in w for w in r.warnings), (part, r.warnings))

    def clean(self, d):
        r = sc.check(d)
        self.assertEqual((r.errors, r.warnings), ([], []))
        return r


class Shape(Base):
    def test_clean(self):
        self.assertEqual(self.clean(story()).notes, [])

    def test_bad_durations(self):
        for bad in (-1, 0, float("nan"), float("inf"), True, "3", None):
            d = story()
            d["scenes"][0]["shots"][0]["seconds"] = bad
            self.errors(d, "seconds")

    def test_bad_types_never_crash(self):
        for bad in (None, 3, "x", [], [1], {}, True):
            for key in ("scenes", "cast", "returns", "seen_by", "audio", "route", "delivery", "ask", "wpm", "seconds", "lead", "lock", "factual", "max_speech"):
                sc.check(story(**{key: bad}))
            for group in ("lines", "shots"):
                sc.check(story(scenes=[{"id": "A", group: bad}]))
                for key in ("id", "speaker", "text", "pause", "take", "claim", "source", "quote", "invented", "seconds", "cast", "lines", "hold", "set", "frame"):
                    d = story()
                    d["scenes"][0][group][0][key] = bad
                    sc.check(d)
        for whole in (None, [], 3, "x"):
            self.errors(whole)

    def test_missing_fields_are_named(self):
        for group, key in (("lines", "speaker"), ("lines", "text"), ("lines", "id"), ("shots", "id"), ("shots", "seconds")):
            d = story()
            del d["scenes"][0][group][0][key]
            self.errors(d, f'"{key}" is missing')

    def test_ids(self):
        d = story()
        d["scenes"][0]["lines"][0]["id"] = "../x"
        self.errors(d, "an id in quotes")
        d = story()
        d["cast"] *= 2
        self.errors(d, "cast id lee is used twice")


class Consistency(Base):
    def test_order_conflict(self):
        d = story()
        d["scenes"][0]["lines"].reverse()
        self.errors(d, "make them agree")

    def test_order_conflict_inside_one_shot(self):
        d = story()
        d["scenes"][0]["shots"][0].update(lines=["b", "a"], seconds=6)
        d["scenes"][0]["shots"].pop()
        d["returns"] = []
        self.errors(d, "make them agree")

    def test_unknown_speaker(self):
        d = story()
        d["scenes"][0]["lines"][0]["speaker"] = "lej"
        self.errors(d, "speaker 'lej'")

    def test_returns(self):
        for shots, part in ((["1", "1"], "same shot twice"), (["1"], "appears once"), (["2", "1"], "out of order"), (["9", "1"], "missing shots")):
            self.errors(story(returns=[{"thing": "x", "shots": shots, "changed": "y"}]), part)
        self.clean(story(returns=[]))

    def test_join_needs_a_reason_when_unusual(self):
        d = story(seconds=12, returns=[])
        two = copy.deepcopy(d["scenes"][0])
        two.update(id="B", join="rhyme")
        for x in two["shots"] + two["lines"]:
            x["id"] += "x"
        for x in two["shots"]:
            x["lines"] = [i + "x" for i in x["lines"]]
        d["scenes"].append(two)
        self.warns(d, "join_why")
        two["join_why"] = "the same shape in a new place"
        self.clean(d)


class Time(Base):
    def test_pause_is_not_speech(self):
        d = story()
        for ln in d["scenes"][0]["lines"]:
            ln["pause"] = 1
        r = self.clean(d)
        self.assertEqual((r.facts["speech_share"], r.facts["voice_seconds"], r.facts["pause_seconds"]), (0.67, 4, 2))

    def test_pause_still_counts_toward_fit(self):
        d = story()
        d["scenes"][0]["lines"][0]["pause"] = 1.5
        self.warns(d, "need 3.5 s")
        d["scenes"][0]["lines"][0]["pause"] = 5
        self.errors(d, "the pauses and recorded lines alone fill it")

    def test_take_beats_estimate(self):
        d = story()
        d["scenes"][0]["lines"][0]["take"] = 2.5
        self.assertEqual(self.clean(d).facts["voice_seconds"], 4.5)
        d["scenes"][0]["lines"][0]["take"] = 3.2
        self.errors(d, "(measured)")
        d = story(wpm=60)
        self.warns(d, "need 4.0 s")
        for ln in d["scenes"][0]["lines"]:
            ln["take"] = 2
        self.clean(d)

    def test_a_recording_cannot_be_squeezed_to_fit_the_rest(self):
        def one_shot(first, second, seconds=3, pause=0):
            d = story(seconds=seconds, returns=[])
            lines = d["scenes"][0]["lines"]
            for ln, take in zip(lines, (first, second)):
                if take:
                    ln["take"] = take
            lines[0]["pause"] = pause
            d["scenes"][0]["shots"] = [{"id": "1", "seconds": seconds, "see": "On", "cast": ["lee"], "lines": ["a", "b"]}]
            return d
        self.errors(one_shot(4, None), "recorded lines alone fill it")      # the take alone is too long
        self.errors(one_shot(2.9, None), "words a minute")                  # 4 words in a tenth of a second
        self.errors(one_shot(3, None), "recorded lines alone fill it")      # nothing left at all
        self.errors(one_shot(1.5, None, pause=1), "words a minute")         # the pause takes the rest
        self.warns(one_shot(1.5, None), "need 3.5 s")                       # 160 a minute: tight, and possible
        self.errors(one_shot(2, 1.5), "(measured)")
        self.assertEqual(sc.check(one_shot(1.5, 1.5)).errors, [])           # an exact fit

    def test_fast_plan_and_fast_take(self):
        self.warns(story(wpm=200), "record a line and listen")
        d = story()
        d["scenes"][0]["lines"][0].update(text="one two three four five six", take=1.5)
        self.warns(d, "was recorded at 240")


class Claims(Base):
    def test_kinds(self):
        for kind in ("fact", "tradition", "inference", True):
            d = story()
            d["scenes"][0]["lines"][0]["claim"] = kind
            self.errors(d, "claims with no source")
        d["scenes"][0]["lines"][0].update(claim="fact", source="here")
        self.warns(d, "quote")
        d["scenes"][0]["lines"][0]["invented"] = "that it was raining"
        self.warns(d, "quote")
        d["scenes"][0]["lines"][0]["quote"] = "words"
        self.clean(d)
        d["scenes"][0]["lines"][0]["claim"] = "probably"
        self.errors(d, "one of")

    def test_factual_video_classifies_words_and_pictures(self):
        d = story(factual=True)
        self.warns(d, "line a, line b, shot 1, shot 2")
        for x in d["scenes"][0]["lines"] + d["scenes"][0]["shots"]:
            x["claim"] = "none"
        self.clean(d)
        d["scenes"][0]["shots"][0].update(text="Cuts waste in half", claim="unresolved")
        self.warns(d, "still to be verified, reworded or cut: shot 1")

    def test_undeclared_is_said_out_loud(self):
        d = story()
        del d["factual"]
        self.assertEqual(len(self.clean(d).notes), 1)


class Folder(Base):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)


class Lock(Folder):
    def drawn(self, d):
        (self.dir / "f.png").write_bytes(b"one")
        for sh in d["scenes"][0]["shots"]:
            sh["frame"] = "f.png"
        return d

    def silent(self, **top):
        d = self.drawn(story(**top))
        d["scenes"][0]["lines"] = []
        for sh in d["scenes"][0]["shots"]:
            sh["lines"] = []
        return d

    def voiced(self, **top):
        (self.dir / "v.mp3").write_bytes(b"a voice")
        return self.drawn(story(**{"audio": "v.mp3", "delivery": "sound", **top}))

    def reply(self, d, code, file=None, played="silent", told="A switch", answer="Off", cut_at=None, **change):
        head = {"Reply": file or code, "Cut": sc.cut_id(d, self.dir), "Question": sc.question_id(d), "Watched": "2026-01-01 10:00", "From": code, "Viewer": "new",
                "Played": played, "Complete": "yes", **change}
        asked = f"Then we asked: {d['ask']}\n{answer}\n\n" if d.get("ask") else ""
        text = ("VIEWER FEEDBACK\n" + "\n".join(f"{k}: {v}" for k, v in head.items()) + f"\n\nWhat happened, in their words:\n{told}\n\n{asked}"
                "Waiting to find out:\n(blank)\n\nUnclear:\n(blank)\n\nWhile watching:\n(no taps)\n\nEND OF FEEDBACK\n")
        (self.dir / "replies").mkdir(exist_ok=True)
        path = self.dir / "replies" / f"{file or code}.txt"
        path.write_text(text.partition(cut_at)[0] if cut_at else text, encoding="utf-8")
        return path

    def new(self, d):
        return sc.check(d, self.dir).facts["people_new"]

    def lock(self, d, viewers=("Ann", "Bo", "Cy"), played="silent", **change):
        for who in viewers:
            self.reply(d, who, played=played)
        d["lock"] = {"by": "Owner", "date": "2026-01-01", "words": "Yes, lock it.", "revision": sc.revision(d),
                     "cut": sc.cut_id(d, self.dir), "gates": {g: "pass" for g in sc.GATES}, **change}
        return d

    def look(self, d, part=None):
        r = sc.check(d, self.dir)
        if part is None:
            self.assertEqual((r.errors, r.facts["status"]), ([], "locked"))
        else:
            self.assertTrue(any(part in e for e in r.errors), (part, r.errors))
            self.assertEqual(r.facts["status"], "provisional")
        return r

    def test_lock(self):
        self.assertEqual(self.clean(story()).facts["status"], "provisional")
        self.look(self.lock(self.silent()))

    def test_with_sound(self):
        self.look(self.lock(self.voiced(), played="sound"))

    def test_any_change_reopens_it(self):
        d = self.lock(self.voiced(), played="sound")
        d["scenes"][0]["lines"][0]["text"] = "First, find a switch."
        self.look(d, "ask the owner again")

    def test_new_sound_or_picture_under_the_old_name_reopens_it(self):
        d = self.lock(self.voiced(), played="sound")
        self.look(d)
        (self.dir / "f.png").write_bytes(b"two")
        self.look(d, "it was given to cut")
        self.look(d, "0 of 3 people")
        (self.dir / "f.png").write_bytes(b"one")
        (self.dir / "v.mp3").write_bytes(b"another voice")
        self.look(d, "it was given to cut")
        (self.dir / "v.mp3").unlink()
        self.look(d, "this is unknown")
        del d["lock"]
        r = sc.check(d, self.dir)                                           # still a usable draft
        self.assertEqual((r.errors, r.facts["cut"]), ([], ""))
        self.assertIn("can't read", r.warnings[0])

    def test_notes_do_not_waste_viewers(self):
        d = self.silent()
        before = sc.cut_id(d, self.dir), sc.revision(d)
        d["scenes"][0]["lead_does"] = "turns the light on"
        self.assertEqual(sc.cut_id(d, self.dir), before[0])
        self.assertNotEqual(sc.revision(d), before[1])

    def test_nothing_missing_can_pass(self):
        ok = {g: "pass" for g in sc.GATES}
        for state in (None, "pending", "revise", "excluded", "excluded: ", True, "excluded: nobody was free"):
            self.look(self.lock(self.silent(), gates={**ok, "viewers": state}), "gate viewers")
        self.look(self.lock(self.silent(), gates={**ok, "P1": "excluded: short of time"}), "gate P1")
        self.look(self.lock(self.silent(), gates={**ok, "S4": "excluded: nothing is lost"}))
        self.look(self.lock(self.silent(), gates={}), "gate S3")
        self.look(self.lock(self.silent(), words=" "), '"words" is missing')
        self.look(self.lock(self.silent(), cut=""), '"cut" is missing')
        d = self.silent()
        del d["factual"]
        self.look(self.lock(d), "factual")
        self.look(self.lock(self.silent(factual=True)), "claims are unresolved")

    def test_a_link_with_no_words_blocks_the_lock(self):
        d = self.silent()
        d["scenes"][0]["shots"][0].update(claim="fact", source="https://example.com")
        self.look(self.lock(d), "claims are unresolved: shot 1")
        d["scenes"][0]["shots"][0]["quote"] = "the light was off"
        self.look(self.lock(d))

    def test_how_many_people(self):
        self.look(self.lock(self.silent(), viewers=("Ann",)), "1 of 3")
        self.look(self.lock(self.silent(route="short"), viewers=("Ann",)))

    def test_who_counts(self):
        d = self.silent()
        bad = {"cut": dict(Cut="00000000"), "owner": dict(Viewer="helping to make it"), "knows": dict(Viewer="knew it"),
               "half": dict(Complete="no"), "part": dict(Played="sound, 40 of 52 seconds"), "twice": dict(Reply="ann")}
        self.reply(d, "ann")
        for code, change in bad.items():
            self.reply(d, code, **change)
        (self.dir / "replies" / "z.txt").write_text("I thought it was great! From: Zed")
        (self.dir / "replies" / "zed.md").write_text("VIEWER FEEDBACK")
        (self.dir / "replies" / "zoe.txt").write_bytes(b"\xff\xfeV\x00")
        r = sc.check(d, self.dir)
        self.assertEqual((r.facts["people_new"], len(r.facts["replies_not_counted"])), (1, 9), r.facts["replies_not_counted"])

    def test_labels_without_answers_are_not_a_reply(self):
        d = self.silent(ask="What was off?")
        for cut_at in ("\n\nWhat happened", "Then we asked", "Waiting to", "While watching", "END OF"):
            self.reply(d, "ann", cut_at=cut_at)
            self.assertEqual(self.new(d), 0, cut_at)
        self.reply(d, "ann", told="")
        self.assertEqual(self.new(d), 0)
        self.reply(d, "ann", answer="(blank)")
        self.assertEqual(self.new(d), 0)
        self.reply(d, "ann", told="I couldn\u2019t follow it.")            # a real answer, and a useful one
        self.assertEqual(self.new(d), 1)

    def test_how_the_text_was_saved_does_not_matter(self):
        d = self.silent(ask="What was off, and then\non again by the end?")
        path = self.reply(d, "ann")
        text = path.read_text(encoding="utf-8")
        for data in (b"\xef\xbb\xbf" + text.encode(), text.replace("\n", "\r\n").encode(), ("Here you go!\n\n" + text + "\nSent from my phone").encode(),
                     text.replace("and then", "and\nthen").encode()):
            path.write_bytes(data)
            self.assertEqual(self.new(d), 1, data)

    def test_a_new_question_stays_open_until_someone_answers_it(self):
        d = self.lock(self.silent(ask="What was off?", route="short"), viewers=("ann",))
        self.look(d)
        d["ask"] = "Who turned it on?"
        del d["lock"]
        self.lock(d, viewers=())                                            # the owner says yes again
        self.assertIn("doesn't answer", " ".join(self.look(d, "0 of 1").facts["replies_not_counted"]))
        self.reply(d, "ann", file="ann-2", Viewer="knew it", Watched="2026-01-02 10:00")   # she needn't be new twice
        self.look(d)

    def test_a_shorter_question_is_a_different_question(self):
        d = self.silent(ask="What colour was the sky? Choose red or blue.")
        self.reply(d, "ann")
        d["ask"] = "What  colour was the sky?\nChoose red or blue."
        self.assertEqual(self.new(d), 1)
        for ask in ("What colour was the sky?", "What colour was the sky? Choose red or blue. Why?", ""):
            d["ask"] = ask
            self.assertEqual(self.new(d), 0, ask)

    def test_replies_in_the_same_minute_keep_their_order(self):
        d = self.silent(ask="What was off?")
        self.reply(d, "p1")
        d["ask"] = "Who turned it on?"
        self.assertEqual(self.new(d), 0)
        self.reply(d, "p1", file="p1-10", Viewer="knew it")
        self.assertEqual(self.new(d), 1)
        self.reply(d, "p1", file="p1-2", Viewer="knew it", Complete="no")
        self.assertEqual(self.new(d), 1)
        self.reply(d, "p1", file="p1-3", Viewer="knew it", Cut="00000000", Watched="2025-12-01 10:00")
        self.assertEqual(self.new(d), 0)                                    # an earlier cut still rules them out

    def test_an_empty_picture_or_sound(self):
        for name in ("f.png", "v.mp3"):
            d = self.lock(self.voiced(), played="sound")
            self.look(d)
            (self.dir / name).write_bytes(b"")
            self.assertIn("is empty", " ".join(self.look(d, "this is unknown").warnings))

    def test_codes_not_names(self):
        d = self.silent()
        self.reply(d, "p1", From="Alex")
        self.reply(d, "p2", From="alex")
        self.reply(d, "p3", From="")
        r = sc.check(d, self.dir)
        self.assertEqual(r.facts["people_new"], 3)
        self.assertTrue(any("check they are different people" in w for w in r.warnings))
        self.reply(d, "p3", file="P3-2", From="Sam")
        self.assertEqual(self.new(d), 3)

    def test_the_first_viewing_is_the_one_that_counts(self):
        d = self.silent()
        self.reply(d, "ann", file="ann-2", Watched="2025-12-01 10:00", Cut="00000000")
        self.reply(d, "ann")
        r = sc.check(d, self.dir)
        self.assertEqual((r.facts["people"], r.facts["people_new"]), (1, 0))
        d = self.voiced()
        self.reply(d, "bo", played="captions")
        self.reply(d, "bo", file="bo-2", played="sound", Watched="2026-01-02 10:00")
        self.assertEqual(self.new(d), 0)

    def test_the_same_seconds_written_two_ways(self):
        d = self.lock(self.silent())
        d["scenes"][0]["shots"][0]["seconds"] = 3.0
        d["seconds"] = 6.0
        self.look(d)
        d["scenes"][0]["shots"][0]["seconds"], d["scenes"][0]["shots"][1]["seconds"] = 3.5, 2.5
        self.look(d, "it was given to cut")

    def test_answers_cannot_pose_as_the_header(self):
        d = self.silent()
        self.reply(d, "ann", Viewer="knew it", told="Viewer: new")
        self.assertEqual(self.new(d), 0)

    def test_it_has_to_be_played_as_people_will_get_it(self):
        self.look(self.lock(self.voiced(), played="captions"), "0 of 3")
        self.look(self.lock(self.drawn(story(delivery="captions")), played="captions"))
        self.look(self.lock(self.drawn(story(delivery="sound")), played="captions"), "names no recording")
        self.look(self.lock(self.drawn(story()), played="captions"), '"delivery" isn\'t set')
        d = self.voiced(delivery="both")
        self.look(self.lock(d, played="sound"), "watched it as \"captions\"")
        self.reply(d, "Cy", played="captions")
        self.look(d)

    def test_sound_effects_with_no_words(self):
        (self.dir / "v.mp3").write_bytes(b"two clicks")
        self.look(self.lock(self.silent(audio="v.mp3", delivery="sound"), played="silent"), "0 of 3")
        self.look(self.lock(self.silent(audio="v.mp3", delivery="sound"), played="sound"))
        self.look(self.lock(self.silent(audio="v.mp3"), played="sound"), '"delivery" isn\'t set')
        self.look(self.lock(self.silent(audio="v.mp3", delivery="captions"), played="silent"))
        d = self.lock(self.silent(audio="v.mp3", delivery="both", route="short"), viewers=("Ann",), played="sound")
        for f in (self.dir / "replies").glob("[BC]*"):
            f.unlink()
        self.look(d, "1 of 2")
        self.reply(d, "Bo", played="silent")
        self.look(d)

    def test_an_unfinished_board_is_not_the_final_cut(self):
        d = self.silent()
        del d["scenes"][0]["shots"][1]["frame"]
        self.look(self.lock(d), "no picture, so nobody has watched the whole cut: 2")

    def test_nobody_yet_is_said_out_loud(self):
        d = self.silent()
        self.assertIn("NO PERSON HAS WATCHED", sc.text_report(sc.check(d, self.dir)))
        self.reply(d, "Ann")
        self.assertNotIn("NO PERSON", sc.text_report(sc.check(d, self.dir)))
        self.errors(story(seen_by=[]), "replies folder")


class Page(Folder):
    def make(self, d, name="p.html"):
        (self.dir / "s.json").write_text(json.dumps(d), encoding="utf-8")
        return subprocess.run([sys.executable, "-B", str(TOOL.with_name("review_page.py")), str(self.dir / "s.json"), str(self.dir / name)],
                              capture_output=True, text=True)

    def data(self):
        page = (self.dir / "p.html").read_text(encoding="utf-8")
        return page, json.loads(page.split("const D = ", 1)[1].split(";\n", 1)[0])

    def test_page(self):
        d = story(ask="What was off?")
        (self.dir / "a.png").write_bytes(b"picture")
        d["scenes"][0]["shots"][0]["frame"] = ["a.png", "a.png"]
        p = self.make(d)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("1 of 2 shots have no picture", p.stdout)
        page, got = self.data()
        self.assertEqual((len(got["images"]), got["shots"][0]["frames"], got["revision"], got["ask"]), (1, [0, 0], sc.revision(d), "What was off?"))
        self.assertNotIn("http", page.replace("http-equiv", ""))

    def test_sound(self):
        def wav(name, seconds):
            with wave.open(str(self.dir / name), "wb") as w:
                w.setparams((1, 2, 8000, 0, "NONE", "NONE"))
                w.writeframes(bytes(int(16000 * seconds)))
        wav("v.wav", 6)
        d = story(audio="v.wav")
        self.assertEqual(self.make(d).returncode, 0)
        _, got = self.data()
        self.assertTrue(got["audio"].startswith("data:audio/"))
        self.assertEqual(got["cut"], sc.cut_id(d, self.dir))
        wav("v.wav", 4)
        self.assertIn("have to match", self.make(d).stderr)
        (self.dir / "v.wav").write_bytes(b"not a recording")
        self.assertIn("isn't a WAV", self.make(d).stderr)

    def test_a_muted_cut_has_no_sound(self):
        (self.dir / "a.mp3").write_bytes(b"scratch")
        p = self.make(story(audio="a.mp3", delivery="captions"))
        self.assertEqual((p.returncode, self.data()[1]["audio"]), (0, ""))
        self.assertIn("no sound yet", self.make(story(delivery="sound")).stdout)

    def test_a_line_cannot_break_out_of_the_page(self):
        d = story()
        d["scenes"][0]["lines"][0]["text"] = "</script><script>alert(1)</script> \u2028"
        self.assertEqual(self.make(d).returncode, 0)
        page, got = self.data()
        self.assertEqual(page.count("<script>"), 1)
        self.assertEqual(got["shots"][0]["lines"][0][1], d["scenes"][0]["lines"][0]["text"])

    def test_no_page_from_a_bad_story(self):
        d = story()
        d["scenes"][0]["shots"][0]["frame"] = "missing.png"
        self.assertEqual(self.make(d).returncode, 1)
        d["scenes"][0]["shots"][0]["frame"] = "empty.png"
        (self.dir / "empty.png").write_bytes(b"")
        self.assertEqual(self.make(d).returncode, 1)
        (self.dir / "empty.png").unlink()
        d["scenes"][0]["shots"][0]["frame"] = "s.json"
        self.assertEqual(self.make(d).returncode, 1)
        d = story()
        d["scenes"][0]["lines"].reverse()
        self.assertEqual(self.make(d).returncode, 1)
        self.assertEqual(self.make(story(), "s.json").returncode, 1)
        self.assertEqual([p.name for p in self.dir.iterdir()], ["s.json"])


class Files(Folder):
    def run_tool(self, d, *args):
        src = self.dir / "s.json"
        src.write_text(d if isinstance(d, str) else json.dumps(d), encoding="utf-8")
        p = subprocess.run([sys.executable, str(TOOL), str(src), *map(str, args)], capture_output=True, text=True)
        self.assertNotIn("Traceback", p.stderr)
        return p

    def test_bad_input_leaves_old_files_alone(self):
        b, v = self.dir / "b.md", self.dir / "v.md"
        orphan, nameless = story(), story()
        orphan["scenes"][0]["shots"][1]["lines"] = []
        del nameless["scenes"][0]["lines"][0]["speaker"]
        for d, code in ((orphan, 1), (nameless, 1), ("{", 2), ("[1]", 1)):
            b.write_text("old board")
            v.write_text("old voice")
            self.assertEqual(self.run_tool(d, "--board", b, "--voiceover", v).returncode, code)
            self.assertEqual((b.read_text(), v.read_text()), ("old board", "old voice"))

    def test_one_bad_path_stops_them_all(self):
        b = self.dir / "b.md"
        b.write_text("old")
        (self.dir / "folder").mkdir()
        self.assertEqual(self.run_tool(story(), "--board", b, "--voiceover", self.dir / "folder").returncode, 2)
        self.assertEqual(b.read_text(), "old")
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["b.md", "folder", "s.json"])

    def test_never_writes_over_the_story(self):
        p = self.run_tool(story(), "--board", self.dir / "s.json")
        self.assertEqual(p.returncode, 2)
        self.assertEqual(json.loads((self.dir / "s.json").read_text()), story())

    def test_exports_agree(self):
        d = story()
        d["scenes"][0]["lines"][0]["pause"] = 1
        d["scenes"][0]["shots"][1]["text"] = "ON | now"
        b, v, w, t = (self.dir / n for n in ("b.md", "v.md", "w.txt", "takes"))
        self.assertEqual(self.run_tool(d, "--board", b, "--voiceover", v, "--words", w, "--takes", t).returncode, 0)
        for f in (b, v, w):
            s = f.read_text()
            self.assertLess(s.index("First,"), s.index("Now "))
        self.assertIn("ON SCREEN: ON \\| now", b.read_text())
        self.assertIn(sc.revision(d), b.read_text())
        self.assertIn(sc.revision(d), v.read_text())
        self.assertEqual({str(p.relative_to(t)): p.read_text() for p in sorted(t.rglob("*.txt"))},
                         {"lee/001-a.txt": "First, find the switch.\n", "lee/002-b.txt": "Now turn it on.\n"})
        for m, names in ((t / "manifest.json", ["lee/001-a.txt", "lee/002-b.txt"]), (self.dir / "w.manifest.json", ["w.txt"] * 2)):
            got = json.loads(m.read_text())
            self.assertEqual((got["revision"], [x["file"] for x in got["lines"]], [x["line"] for x in got["lines"]]), (sc.revision(d), names, ["a", "b"]))
        self.assertNotIn("LEE", w.read_text())
        self.assertEqual(self.run_tool(d, "--takes", t).returncode, 2)

    def test_exact_words_survive_markdown(self):
        d = story(title="A *star*")
        d["scenes"][0]["shots"][1]["text"] = "Type <NAME>\n*NOW* a_b_c `x` [y] R&amp;D"
        d["scenes"][0]["lines"][0]["text"] = "Say <hello> *twice*."
        b, v = sc.board(d), sc.voiceover(d)
        self.assertIn(r"Type \<NAME\><br>\*NOW\* a\_b\_c \`x\` \[y\] R\&amp;D", b)
        for text in (b, v):
            self.assertIn(r"Say \<hello\> \*twice\*.", text)
            self.assertIn(r"# A \*star\*", text)

    def test_moving_a_line_moves_it_everywhere(self):
        d = story()
        before = sc.revision(d)
        d["scenes"][0]["lines"].reverse()
        for sh, i in zip(d["scenes"][0]["shots"], "ba"):
            sh["lines"] = [i]
        self.assertNotEqual(sc.revision(d), before)
        for text in (sc.board(d), sc.voiceover(d)):
            self.assertLess(text.index("Now "), text.index("First,"))


if __name__ == "__main__":
    unittest.main()
