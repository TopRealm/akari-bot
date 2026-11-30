from unittest.mock import patch

from core.tester import Tester, func_case, mock_config
from modules.wiki.config import WikiConfig
from modules.wiki.utils.bot import BotAccount


class _FakeResponse:
    status_code = 200
    cookies = {"session": "test"}

    @staticmethod
    def json():
        return {"query": {"tokens": {"logintoken": "token"}}}


class _FakeClient:
    def __init__(self):
        self.requests = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def get(self, url):
        self.requests.append(("GET", url))
        return _FakeResponse()

    async def post(self, url, data):
        self.requests.append(("POST", url, data))
        return _FakeResponse()


async def _test_custom_user_agent_is_used_for_login_requests():
    user_agent = "AkariBot-test/1.0"
    client = _FakeClient()
    with (
        mock_config(WikiConfig, wiki_bot_user_agent=user_agent),
        patch("modules.wiki.utils.bot.httpx.AsyncClient", return_value=client) as async_client,
    ):
        cookies = await BotAccount._login("https://example.org/api.php", "bot", "password")

    return (
        async_client.call_args.kwargs["headers"] == {"User-Agent": user_agent}
        and len(client.requests) == 2
        and cookies == {"session": "test"}
    )


@func_case
async def test_wiki_bot_login_user_agent(tester: Tester):
    await tester.test(_test_custom_user_agent_is_used_for_login_requests, "登录请求使用配置的 User-Agent")
    return tester
