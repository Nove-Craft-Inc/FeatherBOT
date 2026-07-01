from __future__ import annotations

from aiohttp import web
from urllib.parse import urlparse

from src.config.settings import Settings
from src.services.linking import LinkService


class CallbackServer:
    def __init__(self, settings: Settings, links: LinkService) -> None:
        self._settings = settings
        self._links = links
        self._runner: web.AppRunner | None = None
        self._site: web.TCPSite | None = None

    async def start(self) -> None:
        app = web.Application()
        app.router.add_get("/callbacks/link-confirm", self._confirm_link)
        app.router.add_get("/health", self._health)
        if self._preview_enabled():
            app.router.add_get("/preview/link-success", self._preview_success)
            app.router.add_get("/preview/link-error", self._preview_error)

        self._runner = web.AppRunner(app)
        await self._runner.setup()
        self._site = web.TCPSite(
            self._runner,
            self._settings.callback_host,
            self._settings.callback_port,
        )
        await self._site.start()

    async def close(self) -> None:
        if self._runner is not None:
            await self._runner.cleanup()
            self._runner = None
            self._site = None

    async def _health(self, request: web.Request) -> web.Response:
        return web.json_response({"ok": True})

    async def _preview_success(self, request: web.Request) -> web.Response:
        return web.Response(
            text=self._page(
                title="Discord link confirmed",
                subtitle="Your VoryxRewards account is ready",
                message=(
                    "Your Discord account is now linked with VoryxHost Control Panel. "
                    "You can close this page and start using VoryxRewards commands in Discord."
                ),
                status="success",
            ),
            content_type="text/html",
        )

    async def _preview_error(self, request: web.Request) -> web.Response:
        return web.Response(
            text=self._page(
                title="Link not completed",
                subtitle="We could not confirm this Discord link",
                message="This confirmation link has expired. Please run /link again in Discord.",
                status="error",
            ),
            content_type="text/html",
        )

    async def _confirm_link(self, request: web.Request) -> web.Response:
        result = await self._links.confirm_token(request.query.get("token", ""))
        if not result["ok"]:
            message = self._message_for_error(result["reason"])
            return web.Response(
                text=self._page(
                    title="Link not completed",
                    subtitle="We could not confirm this Discord link",
                    message=message,
                    status="error",
                ),
                content_type="text/html",
            )

        message = (
            "Your Discord account is now linked with VoryxHost Control Panel. "
            "You can close this page and start using VoryxRewards commands in Discord."
        )
        return web.Response(
            text=self._page(
                title="Discord link confirmed",
                subtitle="Your VoryxRewards account is ready",
                message=message,
                status="success",
            ),
            content_type="text/html",
        )

    def _message_for_error(self, reason: str) -> str:
        messages = {
            "expired": "This confirmation link has expired. Please run /link again in Discord.",
            "missing_token": "The confirmation token is missing.",
            "not_found": "This link does not exist, was already used, or was replaced by a newer request.",
        }
        return messages.get(reason, "We could not confirm this Discord link.")

    def _preview_enabled(self) -> bool:
        host = urlparse(self._settings.bot_public_url).hostname
        return host in {"localhost", "127.0.0.1", "::1"}

    def _page(self, title: str, subtitle: str, message: str, status: str) -> str:
        is_success = status == "success"
        badge_text = "Confirmed" if is_success else "Action needed"
        badge_bg = "#e6fffa" if is_success else "#fff5f5"
        badge_color = "#047857" if is_success else "#c53030"
        icon = "OK" if is_success else "!"
        return f"""<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>{title}</title>
  </head>
  <body style="background-color:#f4f4f4;color:#333;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Oxygen,Ubuntu,Cantarell,sans-serif;line-height:1.6;margin:0;padding:20px">
    <main style="background-color:#fff;border-radius:8px;box-shadow:0 4px 6px rgba(0,0,0,.1);margin:48px auto;max-width:600px;overflow:hidden">
      <section style="background:linear-gradient(135deg,#667eea 0,#764ba2 100%);color:#fff;padding:42px 30px;text-align:center">
        <div style="align-items:center;background:rgba(255,255,255,.18);border:1px solid rgba(255,255,255,.35);border-radius:999px;display:inline-flex;font-size:14px;font-weight:700;height:44px;justify-content:center;margin:0 0 18px 0;width:44px">{icon}</div>
        <h1 style="font-size:30px;font-weight:700;line-height:1.2;margin:0 0 10px 0">{title}</h1>
        <p style="font-size:16px;opacity:.92;margin:0">{subtitle}</p>
      </section>
      <section style="padding:40px 30px;text-align:center">
        <div style="background-color:{badge_bg};border-radius:999px;color:{badge_color};display:inline-block;font-size:13px;font-weight:700;letter-spacing:.03em;margin:0 0 24px 0;padding:8px 14px;text-transform:uppercase">{badge_text}</div>
        <h2 style="color:#2d3748;font-size:24px;margin:0 0 15px 0">VoryxRewards</h2>
        <p style="color:#4a5568;font-size:16px;line-height:1.65;margin:0 auto;max-width:460px">{message}</p>
        <div style="background-color:#f7fafc;border:1px solid #e2e8f0;border-radius:8px;margin:32px 0 0 0;padding:22px">
          <p style="color:#4a5568;font-size:14px;line-height:1.5;margin:0">Return to Discord to continue. If this page was opened by mistake, you can close it safely.</p>
        </div>
      </section>
      <footer style="background-color:#f7fafc;border-top:1px solid #e2e8f0;padding:26px;text-align:center">
        <p style="color:#718096;font-size:14px;margin:0 0 8px 0">© 2024-2026 VoryxRewards. All rights reserved.</p>
        <p style="color:#718096;font-size:14px;margin:0">Powered by VoryxHost</p>
      </footer>
    </main>
  </body>
</html>"""
