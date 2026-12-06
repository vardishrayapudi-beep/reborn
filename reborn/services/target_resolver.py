import json
import logging
from pathlib import Path
from typing import Mapping

from reborn.domain.goal import Goal
from reborn.domain.target import Target
from reborn.services.reasoning_client import ReasoningClient

logger = logging.getLogger(__name__)

DEFAULT_REGISTRY_PATH = Path.home() / ".reborn" / "targets.json"


class TargetRegistry:
    """
    A curated, human-maintained list of known targets, keyed by app name
    (case-insensitive). It is the only trusted source of web URLs and
    package ids by default: a model can name an app, but it cannot choose
    what gets opened in a browser or installed on the machine.

    File format (~/.reborn/targets.json):
        {"example app": {"app_name": "Example App",
                         "web_url": "https://app.example.com",
                         "winget_id": "Publisher.Package",
                         "window_hint": "Example",
                         "executable": "C:\\\\Program Files\\\\Example\\\\example.exe"}}
    Find real package ids with `winget search <name>`. "executable" is a bare
    '*.exe' name or an absolute path; it is what lets REBORN launch an app that
    is not one of the built-in ones (see allowed_apps). Invalid entries are
    skipped, not fatal.
    """

    def __init__(self, targets: Mapping[str, Target] | None = None) -> None:
        self._targets = {name.lower(): t for name, t in (targets or {}).items()}

    @classmethod
    def from_json(cls, path: Path | str = DEFAULT_REGISTRY_PATH) -> "TargetRegistry":
        path = Path(path)
        if not path.exists():
            return cls()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            logger.warning("Could not read target registry at %s", path)
            return cls()

        targets: dict[str, Target] = {}
        for key, entry in (raw.items() if isinstance(raw, dict) else []):
            try:
                targets[str(key)] = Target(
                    app_name=entry["app_name"],
                    web_url=entry.get("web_url"),
                    winget_id=entry.get("winget_id"),
                    window_hint=entry.get("window_hint"),
                    executable=entry.get("executable"),
                )
            except (KeyError, TypeError, ValueError, AttributeError):
                logger.warning("Skipping invalid registry entry %r", key)
        return cls(targets)

    def lookup(self, app_name: str) -> Target | None:
        return self._targets.get(app_name.strip().lower())

    def allowed_apps(self) -> dict[str, str]:
        """app name -> executable for every entry that has one. Merge this into
        the Executor's allowlist so curated apps can be launched."""
        return {t.app_name: t.executable for t in self._targets.values() if t.executable}


class TargetResolver:
    """
    Works out which application (if any) a Goal needs, so StrategyEngine
    knows what to get open. Asks the model only to NAME the app; everything
    that could cause side effects is validated by Target, and URLs/package
    ids come from the registry, not the model, unless
    trust_model_suggestions=True is set explicitly.

    Never raises. If the model call fails, the answer is unparseable, or
    the name is invalid, it returns None and Agent proceeds exactly as it
    did before strategies existed. The target phase is an optional
    augmentation, so its failure must not become a new way for a run to
    fail.
    """

    def __init__(
        self,
        reasoning_client: ReasoningClient,
        registry: TargetRegistry | None = None,
        trust_model_suggestions: bool = False,
    ) -> None:
        self._reasoning_client = reasoning_client
        self._registry = registry or TargetRegistry()
        self._trust_model_suggestions = trust_model_suggestions

    def resolve(self, goal: Goal) -> Target | None:
        try:
            raw = self._reasoning_client.complete(self._build_prompt(goal))
            data = json.loads(raw)
        except Exception as exc:
            logger.warning("Target resolution failed: %s", exc)
            return None

        if not isinstance(data, dict) or data.get("needs_target") is not True:
            return None
        app_name = data.get("app_name")
        if not isinstance(app_name, str):
            return None

        known = self._registry.lookup(app_name)
        if known is not None:
            return known

        # Without trust, only the harmless window_hint is taken from the model:
        # URLs and package ids (the fields with side effects) come from the registry.
        fields = (
            ("web_url", "winget_id", "window_hint")
            if self._trust_model_suggestions
            else ("window_hint",)
        )
        try:
            return self._from_model(app_name, data, fields)
        except ValueError:
            logger.warning("Model proposed an invalid target: %r", app_name)
            return None

    def _from_model(self, app_name: str, data: dict, fields: tuple[str, ...]) -> Target:
        """Build from model output, dropping each invalid optional field on
        its own instead of rejecting the whole target. Raises ValueError
        only if the app name itself is invalid."""
        base = {"app_name": app_name.strip()}
        Target(**base)  # raises ValueError right away if the name itself is invalid
        for field_name in fields:
            value = self._clean(data.get(field_name))
            if value is None:
                continue
            try:
                Target(**base, **{field_name: value})
            except ValueError:
                logger.warning("Dropping invalid model-suggested %s: %r", field_name, value)
                continue
            base[field_name] = value
        return Target(**base)

    @staticmethod
    def _clean(value: object) -> str | None:
        return value.strip() if isinstance(value, str) and value.strip() else None

    @staticmethod
    def _build_prompt(goal: Goal) -> str:
        return (
            "Decide whether this desktop goal requires one specific application "
            "or website to be open.\n"
            f"Goal: {goal.objective}\n"
            'Respond ONLY with JSON: {"needs_target": bool, "app_name": string|null, '
            '"web_url": string|null, "winget_id": string|null, "window_hint": string|null}\n'
            "Use null for anything you are not certain of. Never guess a URL or a package id."
        )
