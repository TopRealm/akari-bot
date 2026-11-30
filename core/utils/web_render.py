from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Iterator
from urllib.parse import urlsplit, urlunsplit

from akari_bot_webrender.functions.exceptions import ElementNotFound
from akari_bot_webrender.functions.main import WebRender
from akari_bot_webrender.functions.options import (
    ElementScreenshotOptions,
    PageScreenshotOptions,
    SourceOptions,
    StatusOptions,
    SectionScreenshotOptions,
    LegacyScreenshotOptions,
    RawOptions,
    ReplaceElementScreenshotOptions,
)

from core.config.webrender import WebRenderConfig
from core.constants.path import logs_path
from core.logger import Logger
from core.utils.func import format_url

enable_web_render = WebRenderConfig.enable
remote_web_render_url = format_url(WebRenderConfig.remote_web_render_url)
web_render_browser = WebRenderConfig.browser_type
browser_executable_path = WebRenderConfig.browser_executable_path
remote_only = WebRenderConfig.remote_only


def _redact_web_render_url(url: str) -> str:
    if not url:
        return ""
    parsed = urlsplit(url)
    return urlunsplit((parsed.scheme, parsed.netloc.rsplit("@", 1)[-1], parsed.path, "", ""))


async def _element_failure_diagnostics(page, elements) -> dict:
    selectors = elements if isinstance(elements, list) else [elements]
    details = await page.evaluate(
        """selectors => {
            const navigation = performance.getEntriesByType("navigation")[0];
            return {
                title: (document.title || "").slice(0, 160),
                ready_state: document.readyState,
                content_type: document.contentType,
                navigation_response_status: navigation?.responseStatus ?? null,
                document_html_length: document.documentElement?.outerHTML.length ?? 0,
                user_agent: navigator.userAgent,
                selector_matches: selectors.map(selector => {
                    try {
                        return {selector, count: document.querySelectorAll(selector).length};
                    } catch (error) {
                        return {selector, error: String(error).slice(0, 160)};
                    }
                })
            };
        }""",
        selectors,
    )
    details["final_url"] = _redact_web_render_url(page.url)
    details["frame_urls"] = [_redact_web_render_url(frame.url) for frame in page.frames[:8]]
    details["frame_count"] = len(page.frames)
    details["viewport"] = page.viewport_size
    return details


class DiagnosticWebRender(WebRender):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._request_user_agent: ContextVar[str | None] = ContextVar(
            f"web_render_user_agent_{id(self)}", default=None
        )
        new_page = self.browser.new_page

        # 依赖库不提供逐页 UA 参数，需在 render_page 发起导航前设置请求头。
        async def new_page_with_user_agent(*page_args, **page_kwargs):
            page = await new_page(*page_args, **page_kwargs)
            user_agent = self._request_user_agent.get()
            if user_agent:
                await page.set_extra_http_headers({"User-Agent": user_agent})
            return page

        self.browser.new_page = new_page_with_user_agent

    @contextmanager
    def use_user_agent(self, user_agent: str | None) -> Iterator[None]:
        token = self._request_user_agent.set(user_agent)
        try:
            yield
        finally:
            self._request_user_agent.reset(token)

    async def select_element_and_screenshot(
        self,
        elements,
        page,
        start_time,
        count_time=True,
        output_type="jpeg",
        output_quality=90,
        custom_watermark_info="",
    ):
        try:
            return await super().select_element_and_screenshot(
                elements,
                page,
                start_time,
                count_time=count_time,
                output_type=output_type,
                output_quality=output_quality,
                custom_watermark_info=custom_watermark_info,
            )
        except ElementNotFound:
            try:
                details = await _element_failure_diagnostics(page, elements)
                details["request_user_agent_header"] = self._request_user_agent.get()
            except Exception as error:
                Logger.warning(
                    f"[WebRender] Failed to collect ElementNotFound diagnostics: "
                    f"{type(error).__name__}: {str(error)[:200]}"
                )
            else:
                Logger.error(f"[WebRender] ElementNotFound diagnostics: {details}")
            raise


web_render = DiagnosticWebRender(
    debug=False,
    remote_webrender_url=remote_web_render_url,
    remote_only=remote_only,
    export_logs=True,
    logs_path=str(logs_path),
    headless=WebRenderConfig.headless,
)


async def init_web_render():
    if not enable_web_render:
        Logger.info("WebRender is disabled in the configuration.")
        return False

    # remote_only 的所有操作（包括 status）均由依赖库转发至远端；此时启动本地
    # Playwright 不仅违背配置，还会让无浏览器环境中的可用远端服务被误判为不可用。
    if remote_only:
        return await check_web_render_status()

    initialized = await web_render.browser_init(
        browser_type=web_render_browser,
        executable_path=Path(browser_executable_path) if browser_executable_path else None,
    )
    return bool(initialized) and await check_web_render_status()


async def check_web_render_status() -> bool:
    """检查当前配置所选 WebRender 后端是否可用。"""
    if not enable_web_render:
        return False
    status = await web_render.status()
    return isinstance(status, dict) and bool(status.get("browser_initialized"))


async def close_web_render():
    if not enable_web_render:
        return False
    if remote_only:
        Logger.info("Remote-only WebRender does not own a local browser to close.")
        return True
    return await web_render.browser_close()


__all__ = [
    "web_render",
    "init_web_render",
    "check_web_render_status",
    "close_web_render",
    "ElementScreenshotOptions",
    "PageScreenshotOptions",
    "SourceOptions",
    "StatusOptions",
    "SectionScreenshotOptions",
    "LegacyScreenshotOptions",
    "RawOptions",
    "ReplaceElementScreenshotOptions",
]
