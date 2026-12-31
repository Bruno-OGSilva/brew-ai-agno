from types import SimpleNamespace

import pytest

from scripts import push_private

PUBLIC = "https://github.com/me/app.git"


@pytest.mark.parametrize("url", [PUBLIC, "git@github.com:Me/App.git", "https://github.com/me/app"])
def test_never_pushes_the_index_to_the_public_repo(url):
    with pytest.raises(SystemExit):
        push_private.check_private(url, PUBLIC)


@pytest.mark.parametrize(("status", "allowed"), [(404, True), (200, False), (403, False)])
def test_only_a_repo_that_strangers_cannot_see_is_allowed(monkeypatch, status, allowed):
    reply = SimpleNamespace(status_code=status)
    monkeypatch.setattr(push_private.httpx, "get", lambda *_, **__: reply)
    if allowed:
        push_private.check_private("https://github.com/me/app-private.git", PUBLIC)
    else:
        with pytest.raises(SystemExit):
            push_private.check_private("https://github.com/me/app-private.git", PUBLIC)
