from types import SimpleNamespace
from unittest.mock import patch

from akari_bot_webrender.functions.exceptions import ElementNotFound

from core.tester import Tester, func_case
from core.utils.web_render import DiagnosticWebRender


async def _test_missing_selector_logs_page_context():
    class Page:
        url = "https://example.test/wiki?secret=hidden#section"
        frames = [SimpleNamespace(url="https://example.test/frame?token=hidden")]
        viewport_size = {"width": 720, "height": 1280}

        async def query_selector(self, selector):
            return None

        async def evaluate(self, _script, selectors):
            return {
                "title": "WAF challenge",
                "ready_state": "complete",
                "content_type": "text/html",
                "navigation_response_status": 403,
                "document_html_length": 256,
                "user_agent": "Mozilla/5.0",
                "selector_matches": [{"selector": selector, "count": 0} for selector in selectors],
            }

    renderer = object.__new__(DiagnosticWebRender)
    page = Page()
    with patch("core.utils.web_render.Logger.error") as error_log:
        try:
            await renderer.select_element_and_screenshot([".missing", ".infobox"], page, 0)
        except ElementNotFound:
            pass
        else:
            return False

    details = error_log.call_args.args[0]
    return (
        "WAF challenge" in details
        and "navigation_response_status': 403" in details
        and "selector_matches" in details
        and "final_url': 'https://example.test/wiki'" in details
        and "https://example.test/frame" in details
        and "secret" not in details
        and "token" not in details
    )


@func_case
async def test_web_render_diagnostics(tester: Tester):
    await tester.test(_test_missing_selector_logs_page_context, "ElementNotFound 日志包含页面诊断并移除 URL 查询信息")
    return tester
