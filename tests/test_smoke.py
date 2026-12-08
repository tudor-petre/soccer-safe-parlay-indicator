import importlib

MODULES = [
    "sspi",
    "sspi.sources.polymarket",
    "sspi.sources.kalshi",
    "sspi.sources.fotmob",
    "sspi.sources.sofascore",
    "sspi.matching",
    "sspi.markets",
    "sspi.analytics",
    "sspi.flags",
    "sspi.board",
    "sspi.refresh",
    "sspi.config",
    "sspi.models",
]


def test_every_module_imports():
    for name in MODULES:
        importlib.import_module(name)


def test_config_matches_spec():
    from sspi import config

    assert config.SAFE_P_MIN == 0.75
    assert config.OBSCURE_MIN_GAMES == 10
    assert len(config.MAJOR_LEAGUES) == 9
