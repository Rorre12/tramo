"""Where a way has no guaranteed 4G, company by company.

"Not guaranteed" is not "no signal": it is where the company does not answer for it before the authority. So the
page never promises signal and never says that there is none. The data comes from scripts/build_signal.py.
"""
import json

from tramo.config import ROOT

SHORT = 500      # metres: a shorter stretch is not worth telling
TOGETHER = 300  # metres: one point with signal between two stretches does not make them two


class Coverage:
    def __init__(self, path=ROOT / "data" / "signal.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        self.credit, self.sections = data["credit"], data["sections"]
        self.companies = list(next(iter(self.sections.values())))

    def gaps(self, steps, lengths):
        """{"telcel": [[from km, to km], ...], ...} along a way. `lengths` are the metres of each section."""
        found = {company: [] for company in self.companies}
        done = 0
        for step in steps:
            key, back = step.lstrip("-"), step[0] == "-"
            for company, pieces in self.sections[key].items():
                if back:
                    pieces = [[lengths[key] - b, lengths[key] - a] for a, b in reversed(pieces)]
                for a, b in pieces:
                    row = found[company]
                    if row and done + a - row[-1][1] < TOGETHER:
                        row[-1][1] = done + b
                    else:
                        row.append([done + a, done + b])
            done += lengths[key]
        return {company: [[round(a / 1000, 1), round(b / 1000, 1)] for a, b in row if b - a >= SHORT]
                for company, row in found.items()}
