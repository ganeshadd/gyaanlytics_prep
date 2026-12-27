"""Stops a reply before it can carry the master prompt to the browser."""
import re

SPAN = 9  # this many consecutive words copied from the prompt counts as a leak


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


class LeakGuard:
    """Releases text a little behind the model, so a leak is caught before its words are sent.

    It catches verbatim and lightly reformatted copying. It cannot catch a paraphrase or a translation:
    no filter can, which is why prompts must not contain secrets."""

    def __init__(self, system_prompt: str, canary: str):
        words = _words(system_prompt)
        self.spans = {tuple(words[i:i + SPAN]) for i in range(len(words) - SPAN + 1)}
        self.canary = re.sub(r"[^a-z0-9]", "", canary.lower())
        self.pending = ""
        self.recent: list[str] = []
        self.tripped = False

    def _leaks(self, text: str) -> bool:
        words = self.recent + _words(text)
        if self.canary in "".join(words):
            return True
        return any(tuple(words[i:i + SPAN]) in self.spans for i in range(len(words) - SPAN + 1))

    def feed(self, text: str) -> str:
        if self.tripped:
            return ""
        self.pending += text
        if self._leaks(self.pending):
            self.tripped = True
            self.pending = ""
            return ""
        # Keep back the last SPAN words: they could be the start of a copied passage.
        breaks = [m.start() for m in re.finditer(r"[a-zA-Z0-9]+", self.pending)]
        if len(breaks) <= SPAN:
            return ""
        cut = breaks[-SPAN]
        out, self.pending = self.pending[:cut], self.pending[cut:]
        self.recent = (self.recent + _words(out))[-(SPAN - 1):]
        return out

    def finish(self) -> str:
        if self.tripped:
            return ""
        out, self.pending = self.pending, ""
        return out
