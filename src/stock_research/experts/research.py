"""The questions of one run and what was found, saved after each step so that a run can go on."""

from __future__ import annotations

import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..rag.find import find
from ..rag.find import reword as reword_locally
from ..rag.full_read import full_read
from ..rag.index import FilingIndex, Passage
from . import latest
from .checks import check_answer
from .engine import Ask, Reader, compare

# The most questions a single reading of the report was tested with; see docs/full-read.md.
PER_READING = 27


class Research:
    """By default a strong model reads the report once and answers each question once.

    In 80 saved questions a second reading found no answer the first had missed, and a second
    answer never contradicted the first (docs/token-use.md). ``thorough`` still does both.
    """

    def __init__(self, path: Path, ask: Ask, index: FilingIndex, ticker: str, as_of: str,
                 thorough: bool = False) -> None:
        self._path, self._ask, self._index = path, ask, index
        self._ticker, self._as_of, self._thorough = ticker, as_of, thorough
        self.saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {
            "questions": [], "reworded": {}, "full": {}, "full_reworded": {}, "local": {}}
        self.saved.setdefault("quarterly", {})
        self.filing: list[Passage] = index.whole_filing(ticker, as_of)
        try:
            self.quarterly: list[Passage] = index.whole_filing(ticker, as_of, "quarterly")
        except LookupError:  # the annual report is the newest one
            self.quarterly = []

    def reuse(self, folders: list[Path], letters: str) -> Path | None:
        """Take over an earlier run's answers if they rest on the same filing, which stays the
        newest annual report for a year. ``letters`` are the readers whose questions to take."""
        known = {f"P{p.id}": p.text for p in self.filing}
        for folder in sorted(folders, key=lambda f: f.stat().st_mtime, reverse=True):
            path = folder / "search.json"
            if self.saved["questions"] or not path.exists():
                continue
            old = json.loads(path.read_text(encoding="utf-8"))
            answers = [a for a in old.get("answers", []) if a["id"][0] in letters]
            same = all(id in known for a in answers for id in a["passages_read"]) and all(
                a["check"] == "passed" and not check_answer(a, known) for a in answers)
            if not answers or not same:
                continue
            answers += [a for a in old["answers"] if a["id"][0] == latest.LETTER]
            answers = self._still_latest(answers)
            ids = {a["id"] for a in answers}
            self.saved |= {"answers": answers, "peers": old.get("peers"),
                           "answer_rounds": old.get("answer_rounds", 1), "reused": str(folder),
                           "questions": [q for q in old["questions"] if q["id"] in ids]}
            self.save()
            return folder
        return None

    def _still_latest(self, answers: list[dict]) -> list[dict]:
        """Drop what rests on a quarterly report other than today's; the rest is kept."""
        known = {f"P{p.id}": p.text for p in self.quarterly}

        def holds(found: dict) -> bool:
            return found["check"] == "passed" and not check_answer(found, known) and all(
                id in known for id in found["passages_read"])

        kept = []
        for a in answers:
            if a["id"][0] == latest.LETTER:
                if holds(a):
                    kept.append(a)
                continue
            newer = a.get("update")
            if newer and not (self.quarterly and newer["period"] == self.quarterly[0].period
                              and holds(newer)):
                a = {k: v for k, v in a.items() if k != "update"}
            kept.append(a)
        return kept

    def save(self) -> None:
        write_json(self._path, self.saved)

    @property
    def answers(self) -> list[dict]:
        return self.saved.get("answers", [])

    def ask_for(self, reader: Reader, plan: Callable[[list[dict]], list[dict]],
                year: int | None = None) -> None:
        """Let a reader add questions, unless it already did. ``plan`` is given those asked.

        ``year``, the latest fiscal year, fills in core questions added since a reused run."""
        mine = [q for q in self.saved["questions"] if q["id"].startswith(reader.letter)]
        if not mine:
            self.saved["questions"] += plan(list(self.saved["questions"]))
        else:  # a run reused from before the reader gained a core question still asks it
            asked = {q["question"] for q in self.saved["questions"]}
            last = max(int(q["id"][len(reader.letter):]) for q in mine)
            new = [text.format(year=year) for _, text in getattr(reader, "core", ())
                   if year is not None]
            principles = [principle for principle, _ in getattr(reader, "core", ())][:len(new)]
            added = [{"id": f"{reader.letter}{last + n}", "principle": principle,
                      "question": text, "why": "", "core": True}
                     for n, (principle, text) in enumerate(
                         [(p, t) for p, t in zip(principles, new, strict=True) if t not in asked], 1)]
            if not added:
                return
            self.saved["questions"] += added
        self.save()

    def look_up(self, readers: tuple[Reader, ...], read_whole: bool = True) -> list[dict]:
        """Answer the readers' questions that have no answer yet, and return every answer.

        Without ``read_whole`` only the free local search looks for passages.
        """
        saved = self.saved
        done = {a["id"] for a in self.answers}
        todo = {r.letter: [q for q in saved["questions"] if q["id"].startswith(r.letter)
                           and q["id"] not in done] for r in readers}
        questions = [q for asked in todo.values() for q in asked]
        if not questions:
            return self._bring_up_to_date(readers[0])
        if self._thorough:
            for r in readers:
                new = [q for q in todo[r.letter] if q["id"] not in saved["reworded"]]
                if new:
                    saved["reworded"] |= r.reword(self._ask, new)
                    self.save()
        self._search({q["id"]: q["question"] for q in questions}, read_whole)
        found = {q["id"]: self._passages(q["id"]) for q in questions}
        for q in questions:
            print(f"{q['id']} {len(found[q['id']])} passages: {q['question']}", flush=True)
        for r in readers:
            if todo[r.letter]:
                work = self._both_ways if self._thorough else self._once
                answers, rounds = work(r, todo[r.letter], found)
                saved["answers"] = [*self.answers, *answers]
                saved["answer_rounds"] = max(rounds, saved.get("answer_rounds", 0))
                self.save()
        return self._bring_up_to_date(readers[0])

    def _bring_up_to_date(self, reader: Reader) -> list[dict]:
        """See what the newest quarterly report says about each answer, and what else it brings."""
        if not self.quarterly:
            return self.answers
        saved, period = self.saved, self.quarterly[0].period
        have = {a["id"] for a in self.answers}
        new = [q for q in latest.questions() if q["id"] not in have]
        old = [a for a in self.answers if a["id"][0] != latest.LETTER and "update" not in a]
        asked = {a["id"]: latest.wording(a["question"]) for a in old} | {
            q["id"]: q["question"] for q in new}
        for id, question in asked.items():
            if id not in saved["quarterly"]:
                passages = find(self._index, question, self._ticker, self._as_of,
                                report="quarterly")
                saved["quarterly"][id] = [p.id for _, p in passages]
                print(f"{id} {len(passages)} passages of the quarterly report", flush=True)
                self.save()
        found = {id: [self._index.get(i) for i in saved["quarterly"][id]] for id in asked}
        if old:
            updates = latest.update(self._ask, old, found, period)
            saved["answers"] = [{**a, "update": updates[a["id"]]} if a["id"] in updates else a
                                for a in self.answers]
            self.save()
        if new:
            answers, _ = reader.answer_questions(self._ask, new, found)
            known = {q["id"] for q in saved["questions"]}
            saved["questions"] += [q for q in new if q["id"] not in known]
            saved["answers"] = [*self.answers,
                                *({**a, "agreement": "once", "period": period} for a in answers)]
            self.save()
        return self.answers

    def _passages(self, id: str) -> list[Passage]:
        ways = [self.saved[name].get(id, []) for name in ("full", "full_reworded", "local")]
        return [self._index.get(i) for i in dict.fromkeys(i for way in ways for i in way)]

    def _search(self, asked: dict[str, str], read_whole: bool) -> None:
        saved = self.saved
        wordings = {"full": asked} if read_whole or self._thorough else {}
        if self._thorough:
            wordings["full_reworded"] = {id: saved["reworded"][id] for id in asked}
        # The cloud reads while the local model searches, so neither waits for the other.
        with ThreadPoolExecutor(2) as pool:
            reading = {name: pool.submit(self._read, {id: text for id, text in wording.items()
                                                      if id not in saved[name]})
                       for name, wording in wordings.items()}
            for id, question in asked.items():
                if id not in saved["local"]:
                    # Without the whole reading, other wordings make up for some of it, for free.
                    more = {} if wordings else {"reword": reword_locally}
                    passages = find(self._index, question, self._ticker, self._as_of, **more)
                    saved["local"][id] = [p.id for _, p in passages]
                    self.save()
            for name, job in reading.items():
                saved[name] |= job.result()
                self.save()

    def _once(self, reader: Reader, questions: list[dict],
              found: dict[str, list[Passage]]) -> tuple[list[dict], int]:
        """Answer once, and look again, with the local model's wordings, where nothing was found.

        A gap is the one result the checks cannot tell from a miss.
        """
        answers, rounds = reader.answer_questions(self._ask, questions, found)
        again = {}
        for q, a in zip(questions, answers, strict=True):
            if a["answer"] == "not_stated":
                read = {p.id for p in found[q["id"]]}
                new = [p for _, p in find(self._index, q["question"], self._ticker, self._as_of,
                                          reword=reword_locally) if p.id not in read]
                if new:
                    again[q["id"]] = new
        if again:
            retried, _ = reader.answer_questions(
                self._ask, [q for q in questions if q["id"] in again], again)
            better = {a["id"]: a for a in retried
                      if a["answer"] != "not_stated" and a["check"] == "passed"}
            answers = [better.get(a["id"], a) for a in answers]
        return [{**a, "agreement": "once"} for a in answers], rounds

    def _read(self, asked: dict[str, str]) -> dict[str, list[int]]:
        ids, found = list(asked), {}
        for n in range(0, len(ids), PER_READING):
            some = {id: asked[id] for id in ids[n:n + PER_READING]}
            found |= full_read(self._ask, self.filing, some)
        return found

    def _both_ways(self, reader: Reader, questions: list[dict],
                   found: dict[str, list[Passage]]) -> tuple[list[dict], int]:
        second = [{**q, "question": self.saved["reworded"][q["id"]]} for q in questions]
        with ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(reader.answer_questions, self._ask, asking, found)
                    for asking in (questions, second)]
            (answers, rounds), (again, _) = (job.result() for job in jobs)
        return compare(answers, again), rounds


def write_json(path: Path, data: dict) -> None:
    """Replace the file in one move, so that a stop part-way cannot leave half a file."""
    new = path.with_suffix(".tmp")
    new.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    new.replace(path)
