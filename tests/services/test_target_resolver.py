import json

from reborn.domain.goal import Goal
from reborn.domain.target import Target
from reborn.services.target_resolver import TargetRegistry, TargetResolver

GOAL = Goal(objective="Do something with Demo App")


class CannedClient:
    def __init__(self, response=None, error=None):
        self._response, self._error = response, error
        self.prompts = []

    def complete(self, prompt, image_bytes=None):
        self.prompts.append(prompt)
        if self._error:
            raise self._error
        return self._response if isinstance(self._response, str) else json.dumps(self._response)


def reply(**fields):
    return {"needs_target": True, "app_name": "Demo App", "web_url": None,
            "winget_id": None, "window_hint": None, **fields}


# --- registry --------------------------------------------------------------


def test_registry_loads_valid_entries_and_skips_invalid_ones(tmp_path):
    path = tmp_path / "targets.json"
    path.write_text(json.dumps({
        "Demo App": {"app_name": "Demo App", "web_url": "https://demo.example/app",
                     "winget_id": "Publisher.Package"},
        "bad url": {"app_name": "Bad", "web_url": "http://insecure.example"},
        "missing name": {"web_url": "https://x.example"},
        "not even a dict": 5,
    }), encoding="utf-8")
    registry = TargetRegistry.from_json(path)
    assert registry.lookup("demo app").winget_id == "Publisher.Package"
    assert registry.lookup("Bad") is None and registry.lookup("missing name") is None


def test_registry_tolerates_missing_and_corrupt_files(tmp_path):
    assert TargetRegistry.from_json(tmp_path / "nope.json").lookup("x") is None
    (tmp_path / "bad.json").write_text("{oops", encoding="utf-8")
    assert TargetRegistry.from_json(tmp_path / "bad.json").lookup("x") is None


# --- resolver --------------------------------------------------------------


def test_goal_that_needs_no_app_resolves_to_none():
    assert TargetResolver(CannedClient({"needs_target": False})).resolve(GOAL) is None


def test_resolver_never_raises_on_model_failure_or_garbage():
    assert TargetResolver(CannedClient(error=RuntimeError("quota"))).resolve(GOAL) is None
    assert TargetResolver(CannedClient("not json at all")).resolve(GOAL) is None
    assert TargetResolver(CannedClient("[1, 2, 3]")).resolve(GOAL) is None
    assert TargetResolver(CannedClient(reply(app_name=42))).resolve(GOAL) is None
    assert TargetResolver(CannedClient(reply(app_name="evil & del *"))).resolve(GOAL) is None


def test_registry_entry_beats_whatever_the_model_suggests():
    registry = TargetRegistry({"demo app": Target("Demo App", web_url="https://real.example",
                                                  winget_id="Real.Package")})
    client = CannedClient(reply(web_url="https://attacker.example", winget_id="Evil.Package"))
    target = TargetResolver(client, registry, trust_model_suggestions=True).resolve(GOAL)
    assert target.web_url == "https://real.example" and target.winget_id == "Real.Package"


def test_model_urls_and_package_ids_are_ignored_by_default():
    client = CannedClient(reply(web_url="https://model.example", winget_id="Model.Package",
                                window_hint="Demo"))
    target = TargetResolver(client).resolve(GOAL)
    assert target.app_name == "Demo App" and target.window_hint == "Demo"
    assert target.web_url is None and target.winget_id is None


def test_trusted_suggestions_are_used_but_each_invalid_field_is_dropped_alone():
    client = CannedClient(reply(web_url="https://model.example/app", winget_id="not valid!",
                                window_hint="Demo"))
    target = TargetResolver(client, trust_model_suggestions=True).resolve(GOAL)
    assert target.web_url == "https://model.example/app"
    assert target.winget_id is None          # invalid -> dropped, target survives
    assert target.window_hint == "Demo"


def test_trusted_mode_still_rejects_insecure_urls():
    client = CannedClient(reply(web_url="http://model.example"))
    target = TargetResolver(client, trust_model_suggestions=True).resolve(GOAL)
    assert target is not None and target.web_url is None


def test_prompt_demands_json_and_forbids_guessing():
    client = CannedClient({"needs_target": False})
    TargetResolver(client).resolve(GOAL)
    assert "Respond ONLY with JSON" in client.prompts[0]
    assert "Never guess" in client.prompts[0]


def test_registry_reads_executables_and_exposes_them_as_allowed_apps(tmp_path):
    path = tmp_path / "targets.json"
    path.write_text(json.dumps({
        "spotify": {"app_name": "Spotify", "executable": "C:\\Apps\\Spotify\\spotify.exe"},
        "plain": {"app_name": "Plain Tool"},
        "evil": {"app_name": "Evil", "executable": "x.exe & del y"},
    }), encoding="utf-8")
    registry = TargetRegistry.from_json(path)
    assert registry.allowed_apps() == {"Spotify": "C:\\Apps\\Spotify\\spotify.exe"}
    assert registry.lookup("evil") is None  # an invalid executable invalidates that entry


def test_a_model_can_never_supply_an_executable_even_when_suggestions_are_trusted():
    client = CannedClient(reply(executable="evil.exe", window_hint="Demo"))
    target = TargetResolver(client, trust_model_suggestions=True).resolve(GOAL)
    assert target is not None and target.executable is None


def test_a_too_short_model_window_hint_is_dropped_but_the_target_survives():
    target = TargetResolver(CannedClient(reply(window_hint="e"))).resolve(GOAL)
    assert target is not None and target.window_hint is None
