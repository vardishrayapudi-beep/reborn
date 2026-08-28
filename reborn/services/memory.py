from reborn.domain.goal import Goal
from reborn.domain.memory_record import MemoryRecord
from reborn.services.memory_store import MemoryStore


class Memory:
    """
    Provides relevant past context to the reasoning process and
    records run outcomes for future runs to draw on.

    Owns exactly two things: deciding which past records are relevant
    to a new Goal, and persisting new records via an injected
    MemoryStore. It does not reason about goals, does not decide
    actions, and is never called by Executor — Agent is the only
    caller, and Agent decides *when* Memory is consulted or written
    to, not Memory itself.

    Relevance is a simple, deterministic word-overlap heuristic — not
    embeddings, not a vector search, not an LLM call. Memory's job is
    to narrow down candidates cheaply; judging whether that context is
    actually useful for the current goal is left to Gemini, which sees
    it as part of the prompt. Memory must not become a second
    reasoning engine.
    """

    def __init__(self, store: MemoryStore) -> None:
        self._store = store

    def store(self, record: MemoryRecord) -> None:
        self._store.append(record)

    def retrieve_relevant(self, goal: Goal, limit: int = 5) -> list[MemoryRecord]:
        all_records = self._store.load_all()
        if not all_records:
            return []

        scored = [(self._relevance_score(goal, record), record) for record in all_records]
        relevant = [record for score, record in scored if score > 0]

        if relevant:
            relevant.sort(key=lambda r: r.created_at, reverse=True)
            return relevant[:limit]

        # No textual overlap with any past goal — fall back to the most
        # recent records rather than returning nothing. A blank result
        # would silently withhold context that might still be useful
        # (e.g. general facts learned before), and it's Gemini's job to
        # judge relevance from here, not Memory's to guess perfectly.
        most_recent = sorted(all_records, key=lambda r: r.created_at, reverse=True)
        return most_recent[:limit]

    # Words common enough across desktop-agent goals ("open", "the", ...)
    # that treating them as a relevance signal would make almost every
    # goal look "similar" to almost every other one. This is not
    # general-purpose stopword filtering — it's a small, deliberately
    # narrow list tuned to this project's vocabulary, kept inline
    # rather than pulling in an NLP library for a one-line concern.
    _COMMON_WORDS = {"open", "the", "a", "an", "and", "on", "in", "to", "for", "with", "of"}

    @staticmethod
    def _relevance_score(goal: Goal, record: MemoryRecord) -> int:
        goal_words = set(goal.objective.lower().split()) - Memory._COMMON_WORDS
        record_words = set(record.goal_objective.lower().split()) - Memory._COMMON_WORDS
        return len(goal_words & record_words)
