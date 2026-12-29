from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class Substat:
    key: str
    value: float
    rolls: int  # total rolls: the visible "+N" plus one


@dataclass
class Disc:
    set_name: str
    slot: int
    rarity: str
    level: int
    main_key: str
    main_value: float
    substats: list[Substat]

    @classmethod
    def from_dict(cls, data: dict) -> "Disc":
        return cls(**{**data, "substats": [Substat(**s) for s in data["substats"]]})


@dataclass
class RawStat:
    label: str = ""
    plus: str = ""
    value: str = ""


@dataclass
class RawPanel:
    """Text exactly as OCR returned it."""

    name: str = ""
    level: str = ""
    header: str = ""
    main: RawStat = field(default_factory=RawStat)
    substats: list[RawStat] = field(default_factory=list)


@dataclass
class Record:
    index: int  # position in scan order
    row: int | None
    col: int | None
    raw: RawPanel
    disc: Disc | None = None
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # every correction or inference
    image: str | None = None
    corrected: bool = False
    agent: str | None = None  # who wears it, known only from a showcase check

    @property
    def accepted(self) -> bool:
        return self.disc is not None and not self.problems

    def to_dict(self) -> dict:
        return {**asdict(self), "accepted": self.accepted}

    @classmethod
    def from_dict(cls, data: dict) -> "Record":
        data = {k: v for k, v in data.items() if k != "accepted"}
        raw = data["raw"]
        data["raw"] = RawPanel(
            raw["name"], raw["level"], raw["header"], RawStat(**raw["main"]), [RawStat(**s) for s in raw["substats"]]
        )
        data["disc"] = Disc.from_dict(data["disc"]) if data["disc"] else None
        return cls(**data)
