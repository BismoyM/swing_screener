"""conftest.py -- registers the 'slow' marker for tests_optkit.py.  ai_assisted: true"""


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: long-running reproduction test (~40 s, ~1.2 GB)")
