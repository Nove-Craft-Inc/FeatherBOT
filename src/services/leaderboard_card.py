from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont


class LeaderboardCardRenderer:
    WIDTH = 1040
    HEIGHT = 620

    def render(self, category: str, rows: list[dict[str, Any]]) -> BytesIO:
        image = Image.new("RGB", (self.WIDTH, self.HEIGHT), "#20242b")
        draw = ImageDraw.Draw(image)
        self._rounded(draw, (18, 18, self.WIDTH - 18, self.HEIGHT - 18), 20, "#272d35")
        self._draw_accent(draw)

        draw.text((54, 52), "VoryxRewards Leaderboard", font=self._font(34, bold=True), fill="#ffffff")
        draw.text((56, 92), f"Ranking: {category}", font=self._font(18), fill="#9aa4b2")

        headers = [("USER", 106), ("CHAT", 456), ("VOICE", 594), ("BOT COINS", 732), ("TOTAL", 882)]
        for text, x in headers:
            draw.text((x, 138), text, font=self._font(15, bold=True), fill="#8fb4ff")

        y = 170
        for index, row in enumerate(rows[:10], start=1):
            self._draw_row(draw, index, row, y)
            y += 42

        draw.text((56, self.HEIGHT - 52), "Bot Coins = rewards delivered by VoryxRewards", font=self._font(15), fill="#7f8a99")
        draw.text((self.WIDTH - 254, self.HEIGHT - 52), "VoryxHost.com", font=self._font(15, bold=True), fill="#8fb4ff")

        output = BytesIO()
        image.save(output, format="PNG", optimize=True)
        output.seek(0)
        return output

    def _draw_row(self, draw: ImageDraw.ImageDraw, index: int, row: dict[str, Any], y: int) -> None:
        fill = "#2f3640" if index % 2 else "#2a3038"
        self._rounded(draw, (48, y - 6, self.WIDTH - 48, y + 31), 8, fill)

        rank_color = {1: "#ffd166", 2: "#d1d5db", 3: "#c08457"}.get(index, "#8fb4ff")
        draw.text((66, y), f"#{index}", font=self._font(19, bold=True), fill=rank_color)

        username = str(row.get("feather_username") or row.get("discord_username") or "User")
        username = self._fit_text(draw, username, self._font(20, bold=True), 290)
        draw.text((106, y), username, font=self._font(20, bold=True), fill="#ffffff")
        draw.text((456, y), f"Lv.{int(row['chat_level'])} / {int(row['chat_xp'])}", font=self._font(18), fill="#e5e7eb")
        draw.text((594, y), f"Lv.{int(row['voice_level'])} / {int(row['voice_xp'])}m", font=self._font(18), fill="#e5e7eb")
        draw.text((732, y), self._short_number(int(row["credits"])), font=self._font(18, bold=True), fill="#ffffff")

        total = row.get("total_credits")
        total_text = "-" if total is None else self._short_number(int(total))
        draw.text((882, y), total_text, font=self._font(18, bold=True), fill="#ffffff")

    def _draw_accent(self, draw: ImageDraw.ImageDraw) -> None:
        for offset, color in enumerate(("#667eea", "#6d61bd", "#764ba2")):
            draw.line((54, 34 + offset, self.WIDTH - 54, 34 + offset), fill=color, width=1)

    def _rounded(self, draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], radius: int, fill: str) -> None:
        draw.rounded_rectangle(box, radius=radius, fill=fill)

    def _font(self, size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        font_names = (
            "arialbd.ttf" if bold else "arial.ttf",
            "segoeuib.ttf" if bold else "segoeui.ttf",
            "calibrib.ttf" if bold else "calibri.ttf",
            "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
            "LiberationSans-Bold.ttf" if bold else "LiberationSans-Regular.ttf",
            "FreeSansBold.ttf" if bold else "FreeSans.ttf",
        )
        for font_name in font_names:
            try:
                return ImageFont.truetype(font_name, size)
            except OSError:
                continue

        font_dirs = (
            Path("C:/Windows/Fonts"),
            Path("/usr/share/fonts/truetype/dejavu"),
            Path("/usr/share/fonts/truetype/liberation2"),
            Path("/usr/share/fonts/truetype/freefont"),
            Path("/usr/local/share/fonts"),
        )
        for fonts_dir in font_dirs:
            for font_name in font_names:
                try:
                    return ImageFont.truetype(str(fonts_dir / font_name), size)
                except OSError:
                    continue

        try:
            return ImageFont.load_default(size=size)
        except TypeError:
            return ImageFont.load_default()

    def _fit_text(
        self,
        draw: ImageDraw.ImageDraw,
        text: str,
        font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
        max_width: int,
    ) -> str:
        if draw.textlength(text, font=font) <= max_width:
            return text
        trimmed = text
        while trimmed and draw.textlength(trimmed + "...", font=font) > max_width:
            trimmed = trimmed[:-1]
        return trimmed + "..." if trimmed else "..."

    def _short_number(self, value: int) -> str:
        if value >= 1_000_000:
            return f"{value / 1_000_000:.1f}M".rstrip("0").rstrip(".")
        if value >= 1_000:
            return f"{value / 1_000:.1f}K".rstrip("0").rstrip(".")
        return str(value)
