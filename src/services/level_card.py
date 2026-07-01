from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont


class LevelCardRenderer:
    WIDTH = 920
    HEIGHT = 360
    PADDING = 34

    def render(
        self,
        username: str,
        avatar_bytes: bytes | None,
        chat_progress: dict[str, Any],
        voice_progress: dict[str, Any],
    ) -> BytesIO:
        image = Image.new("RGB", (self.WIDTH, self.HEIGHT), "#20242b")
        draw = ImageDraw.Draw(image)

        self._rounded(draw, (0, 0, self.WIDTH, self.HEIGHT), 22, "#20242b")
        self._rounded(draw, (18, 18, self.WIDTH - 18, self.HEIGHT - 18), 18, "#272d35")
        self._draw_accent(draw)
        self._draw_avatar(image, avatar_bytes)
        self._draw_identity(draw, username)
        self._draw_metric_block(draw, "CHAT", chat_progress, 326, 92, "messages")
        self._draw_metric_block(draw, "VOICE", voice_progress, 326, 216, "min")

        output = BytesIO()
        image.save(output, format="PNG", optimize=True)
        output.seek(0)
        return output

    def _draw_accent(self, draw: ImageDraw.ImageDraw) -> None:
        for offset, color in enumerate(("#667eea", "#6d61bd", "#764ba2")):
            draw.line(
                (34, 34 + offset, self.WIDTH - 34, 34 + offset),
                fill=color,
                width=1,
            )

    def _draw_avatar(self, image: Image.Image, avatar_bytes: bytes | None) -> None:
        size = 172
        x = 72
        y = 82
        avatar = self._load_avatar(avatar_bytes, size)
        mask = Image.new("L", (size, size), 0)
        mask_draw = ImageDraw.Draw(mask)
        mask_draw.ellipse((0, 0, size, size), fill=255)

        ring = Image.new("RGBA", (size + 14, size + 14), (0, 0, 0, 0))
        ring_draw = ImageDraw.Draw(ring)
        ring_draw.ellipse((0, 0, size + 13, size + 13), fill="#667eea")
        ring_draw.ellipse((7, 7, size + 6, size + 6), fill="#272d35")
        image.paste(ring.convert("RGB"), (x - 7, y - 7), ring)
        image.paste(avatar, (x, y), mask)

    def _draw_identity(self, draw: ImageDraw.ImageDraw, username: str) -> None:
        name = self._fit_text(draw, username, self._font(42, bold=True), 220)
        draw.text((62, 268), name, font=self._font(34, bold=True), fill="#ffffff")
        draw.text((64, 308), "VoryxRewards profile", font=self._font(18), fill="#9aa4b2")

    def _draw_metric_block(
        self,
        draw: ImageDraw.ImageDraw,
        label: str,
        progress: dict[str, Any],
        x: int,
        y: int,
        unit: str,
    ) -> None:
        level = int(progress["level"])
        next_level = int(progress["next_level"])
        percent = int(progress["level_percent"])
        current = int(progress["level_progress"])
        total = int(progress.get("level_size", progress.get("level_size_minutes", 1)))
        reward = int(progress["reward_amount"])

        draw.text((x, y), label, font=self._font(20, bold=True), fill="#8fb4ff")
        level_text = f"LEVEL {level}"
        next_text = "MAX" if progress["is_max_level"] else f"NEXT {next_level}"
        draw.text((x + 132, y - 7), level_text, font=self._font(31, bold=True), fill="#ffffff")
        draw.text((x + 366, y - 7), next_text, font=self._font(31, bold=True), fill="#ffffff")

        amount_text = f"{self._short_number(current)} / {self._short_number(total)} {unit}"
        reward_text = f"{reward} VoryxCoins"
        draw.text((x + 132, y + 38), amount_text, font=self._font(23, bold=True), fill="#f5f7fb")
        draw.text((x + 410, y + 40), reward_text, font=self._font(18), fill="#aab4c2")

        self._draw_progress_bar(draw, x + 132, y + 76, 360, 28, percent)

    def _draw_progress_bar(
        self,
        draw: ImageDraw.ImageDraw,
        x: int,
        y: int,
        width: int,
        height: int,
        percent: int,
    ) -> None:
        percent = max(0, min(percent, 100))
        self._rounded(draw, (x, y, x + width, y + height), height // 2, "#4a5058")
        fill_width = max(height, round((percent / 100) * width)) if percent > 0 else 0
        if fill_width:
            self._rounded(draw, (x, y, x + fill_width, y + height), height // 2, "#ffffff")
        draw.text(
            (x + width + 16, y + 2),
            f"{percent}%",
            font=self._font(18, bold=True),
            fill="#cbd5e1",
        )

    def _load_avatar(self, avatar_bytes: bytes | None, size: int) -> Image.Image:
        if avatar_bytes:
            try:
                avatar = Image.open(BytesIO(avatar_bytes)).convert("RGB")
                return avatar.resize((size, size), Image.Resampling.LANCZOS)
            except Exception:
                pass

        avatar = Image.new("RGB", (size, size), "#667eea")
        draw = ImageDraw.Draw(avatar)
        draw.text((size // 2 - 24, size // 2 - 34), "VR", font=self._font(34, bold=True), fill="#ffffff")
        return avatar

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
