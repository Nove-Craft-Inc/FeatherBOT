from __future__ import annotations

import asyncio
import re
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import discord
from discord import app_commands

from src.config.settings import Settings
from src.db.database import Database
from src.services.accounts import AccountService
from src.services.boost_rewards import BoostRewardService
from src.services.callback_server import CallbackServer
from src.services.featherpanel import FeatherPanelClient
from src.services.giveaways import GiveawayService
from src.services.leaderboard_card import LeaderboardCardRenderer
from src.services.level_card import LevelCardRenderer
from src.services.linking import LinkService
from src.services.message_rewards import MessageRewardService
from src.services.qotd_rewards import QotdRewardService
from src.services.rewards import RewardService
from src.services.shiritori import ShiritoriService
from src.services.voice_rewards import VoiceRewardService


class GiveawayJoinView(discord.ui.View):
    def __init__(self, bot: "FeatherBot", disabled: bool = False) -> None:
        super().__init__(timeout=None)
        self.bot = bot
        self.join_button.disabled = disabled
        if disabled:
            self.join_button.label = "Giveaway ended"
            self.join_button.emoji = "\N{LOCK}"
            self.join_button.style = discord.ButtonStyle.secondary

    @discord.ui.button(
        label="Enter giveaway",
        emoji="\N{PARTY POPPER}",
        style=discord.ButtonStyle.success,
        custom_id="giveaway:join",
    )
    async def join_button(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await self.bot.handle_giveaway_entry(interaction)


class GiveawayClaimView(discord.ui.View):
    def __init__(self, bot: "FeatherBot") -> None:
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(
        label="Claim prize",
        emoji="\N{MONEY BAG}",
        style=discord.ButtonStyle.success,
        custom_id="giveaway:claim",
    )
    async def claim_button(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await self.bot.handle_giveaway_claim(interaction)


class LinkEmailModal(discord.ui.Modal, title="Email verification"):
    panel_username = discord.ui.TextInput(
        label="Panel username",
        placeholder="Your VoryxHost Control Panel username",
        min_length=2,
        max_length=64,
    )

    def __init__(self, bot: "FeatherBot") -> None:
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.bot.send_email_link_result(
            interaction,
            str(self.panel_username.value).strip(),
        )


class LinkFallbackView(discord.ui.View):
    def __init__(self, bot: "FeatherBot") -> None:
        super().__init__(timeout=300)
        self.bot = bot

    @discord.ui.button(
        label="Use email verification",
        style=discord.ButtonStyle.primary,
        emoji="\N{ENVELOPE}",
    )
    async def email_button(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await interaction.response.send_modal(LinkEmailModal(self.bot))

    @discord.ui.button(
        label="Instructions",
        style=discord.ButtonStyle.secondary,
        emoji="\N{BOOKS}",
    )
    async def instructions_button(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await self.bot.send_instruction_language_prompt(interaction)


class AccountInstructionsView(discord.ui.View):
    def __init__(self, bot: "FeatherBot") -> None:
        super().__init__(timeout=300)
        self.bot = bot

    @discord.ui.button(
        label="Instructions",
        style=discord.ButtonStyle.primary,
        emoji="\N{BOOKS}",
    )
    async def instructions_button(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await self.bot.send_instruction_language_prompt(interaction)


class InstructionLanguageView(discord.ui.View):
    LANGUAGES = {
        "en": ("English", "🇺🇸"),
        "es": ("Español", "🇪🇸"),
        "pt": ("Português", "🇵🇹"),
        "fr": ("Français", "🇫🇷"),
        "de": ("Deutsch", "🇩🇪"),
    }

    def __init__(self, bot: "FeatherBot") -> None:
        super().__init__(timeout=300)
        self.bot = bot
        for language_code, (label, emoji) in self.LANGUAGES.items():
            self.add_item(InstructionLanguageButton(language_code, label, emoji))


class InstructionLanguageButton(discord.ui.Button):
    def __init__(self, language_code: str, label: str, emoji: str) -> None:
        super().__init__(
            label=label,
            emoji=emoji,
            style=discord.ButtonStyle.secondary,
        )
        self.language_code = language_code

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if not isinstance(view, InstructionLanguageView):
            return
        await view.bot.send_link_instructions(interaction, self.language_code)


class FeatherBot(discord.Client):
    COLOR_SUCCESS = discord.Color.from_rgb(39, 174, 96)
    COLOR_INFO = discord.Color.from_rgb(52, 152, 219)
    COLOR_WARNING = discord.Color.from_rgb(241, 196, 15)
    COLOR_ERROR = discord.Color.from_rgb(231, 76, 60)

    def __init__(self, settings: Settings) -> None:
        intents = discord.Intents.default()
        intents.guilds = True
        intents.message_content = True
        intents.members = True
        intents.messages = True
        intents.voice_states = True

        super().__init__(intents=intents)
        self.settings = settings
        self.tree = app_commands.CommandTree(self)
        self.db = Database(settings)
        self.featherpanel = FeatherPanelClient(settings)
        self.accounts = AccountService(self.db, self.featherpanel)
        self.boost_rewards = BoostRewardService(settings, self.db, self.featherpanel)
        self.links = LinkService(settings, self.db, self.featherpanel)
        self.rewards = RewardService(settings, self.db, self.featherpanel)
        self.message_rewards = MessageRewardService(settings, self.db, self.featherpanel)
        self.qotd_rewards = QotdRewardService(settings, self.db, self.featherpanel)
        self.shiritori = ShiritoriService(settings, self.db, self.featherpanel)
        self.giveaways = GiveawayService(self.db, self.featherpanel)
        self.voice_rewards = VoiceRewardService(settings, self.db, self.featherpanel)
        self.level_cards = LevelCardRenderer()
        self.leaderboard_cards = LeaderboardCardRenderer()
        self.callback_server = CallbackServer(settings, self.links)
        self._recent_channel_messages: dict[int, deque[tuple[int, datetime]]] = {}
        self._voice_reward_task: asyncio.Task[None] | None = None
        self._shiritori_task: asyncio.Task[None] | None = None
        self._giveaway_task: asyncio.Task[None] | None = None
        self._maintenance_mode = False

    async def setup_hook(self) -> None:
        await self.db.connect()
        await self.db.run_migration_file(Path("sql/001_init.sql"))
        self._maintenance_mode = await self._load_maintenance_mode()
        await self.featherpanel.connect()
        await self.shiritori.connect()
        await self.callback_server.start()
        self.add_view(GiveawayJoinView(self))
        self.add_view(GiveawayClaimView(self))
        self._register_commands()
        await self._sync_app_commands()
        self._voice_reward_task = asyncio.create_task(self._voice_reward_loop())
        self._shiritori_task = asyncio.create_task(self._shiritori_expiration_loop())
        self._giveaway_task = asyncio.create_task(self._giveaway_expiration_loop())

    async def on_ready(self) -> None:
        await self.change_presence(
            activity=discord.CustomActivity(name="Regalando moneditas UwU!"),
            status=discord.Status.online,
        )

    async def close(self) -> None:
        if self._giveaway_task is not None:
            self._giveaway_task.cancel()
            try:
                await self._giveaway_task
            except asyncio.CancelledError:
                pass
            self._giveaway_task = None
        if self._shiritori_task is not None:
            self._shiritori_task.cancel()
            try:
                await self._shiritori_task
            except asyncio.CancelledError:
                pass
            self._shiritori_task = None
        if self._voice_reward_task is not None:
            self._voice_reward_task.cancel()
            try:
                await self._voice_reward_task
            except asyncio.CancelledError:
                pass
            self._voice_reward_task = None
        await self.callback_server.close()
        await self.shiritori.close()
        await self.featherpanel.close()
        await self.db.close()
        await super().close()

    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot:
            return
        if self._maintenance_mode and not self._is_bypass_user(message.author.id):
            return

        if isinstance(message.channel, discord.Thread):
            if await self._handle_shiritori_message(message):
                return
            await self._handle_qotd_message(message)

        if str(message.channel.id) not in self.settings.message_reward_channel_ids:
            return

        has_recent_peer = self._has_recent_peer(message)
        account = await self.accounts.resolve_from_panel(
            message.author.id,
            str(message.author),
        )
        try:
            if account:
                result = await self.message_rewards.record_message(
                    account,
                    message.guild.id if message.guild else 0,
                    message.channel.id,
                    message.content,
                    has_recent_peer,
                    self._maintenance_mode,
                )
                if result.get("rewarded"):
                    parts = []
                    if result.get("message_reward_amount"):
                        parts.append(
                            f"**{result['message_reward_amount']} VoryxCoins** for chat activity"
                        )
                    if result.get("level_bonus_amount"):
                        parts.append(
                            f"**{result['level_bonus_amount']} VoryxCoins** as a level-up bonus"
                        )
                    reward_text = " and ".join(parts) if parts else f"**{result['amount']} VoryxCoins**"
                    title = "Level up" if result.get("level_up") else "Activity reward"
                    level_text = (
                        f"Advanced from level **{result['previous_level']}** to **{result['level']}**."
                        if result.get("level_up")
                        else f"Current level: **{result['level']}**."
                    )
                    await message.channel.send(
                        embed=self._embed_for_user(
                            title=title,
                            description=(
                                f"{message.author.mention} earned {reward_text}.\n"
                                f"{level_text}"
                            ),
                            color=self.COLOR_SUCCESS,
                            user=message.author,
                        )
                    )
        finally:
            self._remember_channel_message(message)

    async def on_member_update(
        self,
        before: discord.Member,
        after: discord.Member,
    ) -> None:
        if before.premium_since is not None or after.premium_since is None:
            return
        if (
            self.settings.discord_guild_id
            and str(after.guild.id) != self.settings.discord_guild_id
        ):
            return

        account = await self.accounts.resolve_from_panel(after.id, str(after))
        if not account:
            try:
                await after.send(
                    embed=self._embed_for_user(
                        title="Thank you for boosting!",
                        description=(
                            f"Your **{self.settings.boost_reward_amount:,} VoryxCoins** "
                            "reward is waiting, but your Discord account is not linked yet.\n\n"
                            "Use `/link panel_username` in the server and contact staff so "
                            "they can review this boost."
                        ),
                        color=discord.Color.from_rgb(244, 127, 255),
                        user=after,
                    )
                )
            except discord.HTTPException:
                pass
            return

        try:
            result = await self.boost_rewards.reward_boost(
                account,
                after.guild.id,
                after.premium_since,
            )
        except Exception as exc:
            print(f"Boost reward failed for {after.id}: {exc}")
            return
        if not result.get("rewarded"):
            return

        embed = self._embed_for_user(
            title="Server boost reward",
            description=(
                f"Thank you for boosting **{after.guild.name}**!\n\n"
                f"You received **{result['amount']:,} VoryxCoins** in "
                "VoryxHost Control Panel."
            ),
            color=discord.Color.from_rgb(244, 127, 255),
            user=after,
        )
        try:
            await after.send(embed=embed)
        except discord.HTTPException:
            pass

        if self.settings.boost_reward_channel_id:
            channel = after.guild.get_channel(
                int(self.settings.boost_reward_channel_id)
            )
            if channel is None:
                try:
                    channel = await after.guild.fetch_channel(
                        int(self.settings.boost_reward_channel_id)
                    )
                except discord.HTTPException:
                    channel = None
            if isinstance(channel, discord.abc.Messageable):
                try:
                    await channel.send(
                        embed=self._embed_for_user(
                            title="Thank you for boosting!",
                            description=(
                                f"{after.mention} boosted the server and received "
                                f"**{result['amount']:,} VoryxCoins**."
                            ),
                            color=discord.Color.from_rgb(244, 127, 255),
                            user=after,
                        )
                    )
                except discord.HTTPException:
                    pass

    async def _handle_qotd_message(self, message: discord.Message) -> None:
        if not self.settings.qotd_channel_id:
            return
        thread = message.channel
        if not isinstance(thread, discord.Thread):
            return
        if str(thread.parent_id) != self.settings.qotd_channel_id:
            return
        if thread.owner_id == message.author.id:
            return
        if not message.content.strip():
            return

        created_at = thread.created_at
        if discord.utils.utcnow() - created_at > timedelta(hours=self.settings.qotd_window_hours):
            return

        account = await self.accounts.resolve_from_panel(
            message.author.id,
            str(message.author),
        )
        if not account:
            return

        try:
            result = await self.qotd_rewards.reward_participation(
                account,
                message.guild.id if message.guild else 0,
                thread.id,
            )
        except Exception as exc:
            print(f"QOTD reward failed for {message.author.id}: {exc}")
            return

        if not result.get("rewarded"):
            return

        await thread.send(
            embed=self._embed_for_user(
                title="QOTD participation",
                description=(
                    f"{message.author.mention} received **{result['amount']} VoryxCoins** "
                    "for participating in the question of the day."
                ),
                color=self.COLOR_SUCCESS,
                user=message.author,
            )
        )

    async def _handle_shiritori_message(self, message: discord.Message) -> bool:
        thread = message.channel
        if not isinstance(thread, discord.Thread):
            return False

        game = await self.shiritori.get_game(thread.id)
        if not game:
            return False
        if game["status"] != "active":
            return True

        account = await self.accounts.get_linked_account(message.author.id)
        if not account:
            await message.reply(
                "Necesitas vincular tu cuenta con `/link` antes de jugar.",
                mention_author=False,
                delete_after=8,
            )
            return True

        result = await self.shiritori.process_word(
            thread.id,
            message.author.id,
            account,
            message.content,
        )
        if result.get("accepted"):
            try:
                await message.add_reaction("✅")
            except discord.HTTPException:
                pass
            await message.reply(
                f"Valida. La siguiente palabra debe comenzar con **{result['required_letter'].upper()}**.",
                mention_author=False,
                delete_after=8,
            )
            return True

        if result.get("reason") == "expired":
            finish = await self.shiritori.finish_game(thread.id, "timeout")
            if finish.get("finished"):
                await self._announce_shiritori_finish(thread, finish)
            return True

        messages = {
            "single_word": "Envia una sola palabra, sin numeros, espacios ni signos.",
            "too_short": "La palabra debe tener al menos 3 letras.",
            "same_player": "No puedes jugar dos turnos seguidos. Debe responder otra persona.",
            "wrong_letter": (
                f"La palabra debe comenzar con **{str(result.get('required_letter', '')).upper()}**."
            ),
            "blocked": "Esa palabra esta bloqueada para Shiritori.",
            "unknown_word": "No reconozco esa palabra en el diccionario español.",
            "dictionary_unavailable": (
                "El diccionario externo no esta disponible en este momento. "
                "Intenta nuevamente en unos segundos."
            ),
            "repeated": "Esa palabra ya fue utilizada en esta partida.",
            "not_active": "Esta partida ya termino.",
        }
        try:
            await message.add_reaction("❌")
        except discord.HTTPException:
            pass
        await message.reply(
            messages.get(result.get("reason"), "La palabra no es valida."),
            mention_author=False,
            delete_after=8,
        )
        return True

    def _register_commands(self) -> None:
        @self.tree.command(name="ping", description="Comprueba si el bot esta online.")
        async def ping(interaction: discord.Interaction) -> None:
            if await self._block_for_maintenance(interaction):
                return
            await interaction.response.send_message(
                embed=self._embed(
                    title="VoryxRewards esta online",
                    description="Todo listo para entregar VoryxCoins.",
                    color=self.COLOR_SUCCESS,
                    interaction=interaction,
                )
            )

        @self.tree.command(name="balance", description="Check your current credits in VoryxHost Control Panel.")
        async def balance(interaction: discord.Interaction) -> None:
            await interaction.response.defer()
            if await self._block_for_maintenance(interaction):
                return
            account = await self.accounts.resolve_from_panel(interaction.user.id, str(interaction.user))
            if not account:
                await self.send_unlinked_account_message(
                    interaction,
                    "connect your VoryxHost Control Panel account before checking your balance",
                )
                return

            data = await self.featherpanel.get_user_credits(int(account["feather_user_id"]))
            credits = self._extract_credits(data)
            feather_username = account.get("feather_username") or "cuenta vinculada"
            if credits is None:
                await interaction.followup.send(
                    embed=self._embed(
                        title="No pude leer tu cartera",
                        description=f"The `{feather_username}` account is linked, but VoryxHost Control Panel did not return a valid balance.",
                        color=self.COLOR_ERROR,
                        interaction=interaction,
                    )
                )
                return
            await interaction.followup.send(
                embed=self._embed(
                    title="Tu cartera",
                    description=f"`{feather_username}` tiene **{credits} VoryxCoins** disponibles.",
                    color=self.COLOR_INFO,
                    interaction=interaction,
                )
            )

        @self.tree.command(name="link", description="Link Discord to your VoryxHost Control Panel account.")
        @app_commands.describe(
            panel_username="Optional. Use this only if you need email verification."
        )
        async def link(interaction: discord.Interaction, panel_username: str | None = None) -> None:
            await interaction.response.defer()
            if await self._block_for_maintenance(interaction):
                return
            try:
                result = await self.accounts.link_from_panel_discord(
                    interaction.user.id,
                    str(interaction.user),
                )
            except Exception as exc:
                print(f"Panel Discord link failed for {interaction.user.id}: {exc}")
                result = {"ok": False, "reason": "panel_error"}

            if result["ok"]:
                await self.send_panel_link_success(interaction, result)
                return

            if panel_username and panel_username.strip():
                await self.send_email_link_result(interaction, panel_username.strip())
                return

            await interaction.followup.send(
                embed=self._embed(
                    title="Account not linked",
                    description=(
                        "I could not find a VoryxHost Control Panel account that already has "
                        f"{interaction.user.mention}'s Discord account connected.\n\n"
                        "You can connect Discord from the panel and run `/link` again, or use "
                        "the email verification method."
                    ),
                    color=self.COLOR_WARNING,
                    interaction=interaction,
                ),
                view=LinkFallbackView(self),
            )

        @self.tree.command(name="validarlink", description="Valida si un usuario de Discord tiene cuenta vinculada.")
        @app_commands.describe(usuario="Usuario de Discord que quieres validar")
        async def validarlink(interaction: discord.Interaction, usuario: discord.Member) -> None:
            await interaction.response.defer()
            if await self._block_for_maintenance(interaction):
                return
            permissions = getattr(interaction.user, "guild_permissions", None)
            if permissions is None or not permissions.manage_guild:
                await interaction.followup.send(
                    embed=self._embed(
                        title="Permission required",
                        description="Only users with Manage Server permission can validate links.",
                        color=self.COLOR_ERROR,
                        interaction=interaction,
                    )
                )
                return

            account = await self.accounts.get_linked_account(usuario.id)
            if not account:
                await interaction.followup.send(
                    embed=self._embed_for_user(
                        title="Account not linked",
                        description=f"{usuario.mention} does not have a linked VoryxHost Control Panel account.",
                        color=self.COLOR_WARNING,
                        user=usuario,
                        footer_prefix="Validated by",
                    )
                )
                return

            verified_at = account.get("verified_at") or "unknown"
            linked_at = account.get("linked_at") or "unknown"
            feather_username = account.get("feather_username") or "unknown user"
            link_method = account.get("link_method") or "unknown"
            await interaction.followup.send(
                embed=self._embed_for_user(
                    title="Account linked",
                    description=(
                        f"{usuario.mention} is linked to `{feather_username}`.\n"
                        f"VoryxHost Control Panel ID: **{account['feather_user_id']}**\n"
                        f"Method: **{link_method}**\n"
                        f"Linked: **{linked_at}**\n"
                        f"Verified: **{verified_at}**"
                    ),
                    color=self.COLOR_SUCCESS,
                    user=usuario,
                    footer_prefix="Validated by",
                )
            )

        @self.tree.command(name="daily", description="Reclama tu recompensa diaria progresiva.")
        async def daily(interaction: discord.Interaction) -> None:
            await interaction.response.defer()
            if await self._block_for_maintenance(interaction):
                return
            account = await self.accounts.resolve_from_panel(interaction.user.id, str(interaction.user))
            if not account:
                await self.send_unlinked_account_message(
                    interaction,
                    "connect your VoryxHost Control Panel account before claiming VoryxCoins",
                )
                return

            try:
                result = await self.rewards.claim_daily(account)
            except Exception:
                await interaction.followup.send(
                    embed=self._embed(
                        title="Daily no acreditado",
                        description="No pude entregar tu recompensa en este momento. Intenta de nuevo mas tarde.",
                        color=self.COLOR_ERROR,
                        interaction=interaction,
                    )
                )
                return

            if not result["claimed"]:
                await interaction.followup.send(
                    embed=self._embed(
                        title="Daily ya reclamado",
                        description=(
                            f"Ya recibiste tu recompensa de hoy. Tu racha actual es de **{result['streak']} dias**.\n"
                            f"Podras reclamar de nuevo en **{result.get('retry_after', 'unas horas')}**."
                        ),
                        color=self.COLOR_WARNING,
                        interaction=interaction,
                    )
                )
                return

            await interaction.followup.send(
                embed=self._embed(
                    title="Daily reclamado",
                    description=f"Ganaste **{result['amount']} VoryxCoins**. Tu racha actual es de **{result['streak']} dias**.",
                    color=self.COLOR_SUCCESS,
                    interaction=interaction,
                )
            )

        @self.tree.command(name="level", description="Muestra tu progreso por mensajes validos.")
        async def level(interaction: discord.Interaction) -> None:
            await interaction.response.defer()
            if await self._block_for_maintenance(interaction):
                return
            account = await self.accounts.get_linked_account(interaction.user.id)
            if not account:
                await self.send_unlinked_account_message(
                    interaction,
                    "connect your VoryxHost Control Panel account before earning levels",
                )
                return

            chat_progress = await self.message_rewards.get_progress(interaction.user.id)
            voice_progress = await self.voice_rewards.get_progress(interaction.user.id)
            try:
                avatar_bytes = await self._download_avatar(interaction.user)
                card = self.level_cards.render(
                    username=interaction.user.display_name,
                    avatar_bytes=avatar_bytes,
                    chat_progress=chat_progress,
                    voice_progress=voice_progress,
                )
            except Exception:
                await interaction.followup.send(
                    embed=self._embed(
                        title="No pude generar tu tarjeta",
                        description="Tu progreso esta guardado, pero no pude crear la imagen de nivel en este momento.",
                        color=self.COLOR_ERROR,
                        interaction=interaction,
                    )
                )
                return

            await interaction.followup.send(file=discord.File(card, filename="level-card.png"))

        @self.tree.command(name="rewardinfo", description="Muestra tus recompensas actuales por actividad.")
        async def rewardinfo(interaction: discord.Interaction) -> None:
            await interaction.response.defer()
            if await self._block_for_maintenance(interaction):
                return
            account = await self.accounts.get_linked_account(interaction.user.id)
            if not account:
                await self.send_unlinked_account_message(
                    interaction,
                    "connect your VoryxHost Control Panel account before checking your rewards",
                )
                return

            chat_progress = await self.message_rewards.get_progress(interaction.user.id)
            voice_progress = await self.voice_rewards.get_progress(interaction.user.id)
            chat_level_line = (
                "Ya estas en el nivel maximo de chat configurado."
                if chat_progress["is_max_level"]
                else (
                    f"Te faltan **{chat_progress['messages_until_level']} mensajes** "
                    f"para llegar al nivel **{chat_progress['next_level']}**."
                )
            )
            voice_level_line = (
                "Ya estas en el nivel maximo de voz configurado."
                if voice_progress["is_max_level"]
                else (
                    f"Te faltan **{voice_progress['minutes_until_level']} minutos** "
                    f"para llegar al nivel de voz **{voice_progress['next_level']}**."
                )
            )
            await interaction.followup.send(
                embed=self._embed(
                    title="Tus recompensas",
                    description=(
                        "**Chat**\n"
                        f"Nivel actual: **{chat_progress['level']}**\n"
                        f"Pago actual: **{chat_progress['reward_amount']} VoryxCoins** "
                        f"cada **{chat_progress['batch_size']} mensajes validos**.\n"
                        f"Faltan **{chat_progress['messages_until_reward']} mensajes** para tu proximo pago.\n"
                        f"{chat_level_line}\n\n"
                        "**Voz**\n"
                        f"Nivel actual: **{voice_progress['level']}**\n"
                        f"Pago actual: **{voice_progress['reward_amount']} VoryxCoins** "
                        f"cada **{voice_progress['batch_minutes']} minutos validos**.\n"
                        f"Faltan **{voice_progress['minutes_until_reward']} minutos** para tu proximo pago.\n"
                        f"{voice_level_line}"
                    ),
                    color=self.COLOR_INFO,
                    interaction=interaction,
                )
            )

        giveaway_group = app_commands.Group(
            name="giveaway",
            description="Create and manage VoryxRewards giveaways.",
        )

        @giveaway_group.command(name="create", description="Create a VoryxCoins giveaway.")
        @app_commands.describe(
            title="Giveaway title",
            prize="VoryxCoins awarded to each winner",
            duration="Giveaway duration. Examples: 30m, 2h, 1d12h, 45s",
            winners="Number of winners",
            chat_level="Minimum chat level",
            voice_level="Minimum voice level",
            required_role="Optional role required to enter",
        )
        async def giveaway_create(
            interaction: discord.Interaction,
            title: app_commands.Range[str, 3, 128],
            prize: app_commands.Range[int, 1, 1000000],
            duration: app_commands.Range[str, 1, 24],
            winners: app_commands.Range[int, 1, 10] = 1,
            chat_level: app_commands.Range[int, 0, 20] = 0,
            voice_level: app_commands.Range[int, 0, 20] = 0,
            required_role: discord.Role | None = None,
        ) -> None:
            await interaction.response.defer(ephemeral=True)
            permissions = getattr(interaction.user, "guild_permissions", None)
            if permissions is None or not permissions.manage_guild:
                await interaction.followup.send(
                    "You need the Manage Server permission to create giveaways.",
                    ephemeral=True,
                )
                return
            if interaction.guild is None or interaction.channel is None:
                await interaction.followup.send(
                    "This command can only be used inside a server.",
                    ephemeral=True,
                )
                return

            try:
                duration_delta = self._parse_duration(str(duration))
            except ValueError as exc:
                await interaction.followup.send(str(exc), ephemeral=True)
                return

            ends_at = discord.utils.utcnow() + duration_delta
            temporary = {
                "title": str(title),
                "description": "",
                "prize_amount": int(prize),
                "winner_count": int(winners),
                "min_chat_level": int(chat_level),
                "min_voice_level": int(voice_level),
                "required_role_id": str(required_role.id) if required_role else None,
                "ends_at": ends_at.replace(tzinfo=None),
                "status": "active",
                "entry_count": 0,
            }
            message = await interaction.channel.send(
                embed=self._giveaway_embed(temporary, guild=interaction.guild),
                view=GiveawayJoinView(self),
            )
            try:
                giveaway_id = await self.giveaways.create(
                    guild_id=interaction.guild.id,
                    channel_id=interaction.channel.id,
                    message_id=message.id,
                    created_by=interaction.user.id,
                    title=str(title),
                    prize_amount=int(prize),
                    winner_count=int(winners),
                    ends_at=ends_at.replace(tzinfo=None),
                    min_chat_level=int(chat_level),
                    min_voice_level=int(voice_level),
                    required_role_id=required_role.id if required_role else None,
                )
            except Exception:
                await message.delete()
                raise

            temporary["id"] = giveaway_id
            await message.edit(
                embed=self._giveaway_embed(temporary, guild=interaction.guild),
                view=GiveawayJoinView(self),
            )
            await interaction.followup.send(
                f"Giveaway **#{giveaway_id}** created: {message.jump_url}",
                ephemeral=True,
            )

        @giveaway_group.command(name="end", description="End a giveaway early.")
        @app_commands.describe(giveaway_id="ID shown when the giveaway was created")
        async def giveaway_finish(
            interaction: discord.Interaction,
            giveaway_id: app_commands.Range[int, 1],
        ) -> None:
            await interaction.response.defer(ephemeral=True)
            permissions = getattr(interaction.user, "guild_permissions", None)
            if permissions is None or not permissions.manage_guild:
                await interaction.followup.send(
                    "You need the Manage Server permission to end giveaways.",
                    ephemeral=True,
                )
                return
            giveaway = await self.giveaways.get(int(giveaway_id))
            if not giveaway or (
                interaction.guild_id is not None
                and str(interaction.guild_id) != str(giveaway["guild_id"])
            ):
                await interaction.followup.send("I could not find that giveaway.", ephemeral=True)
                return

            result = await self._finalize_giveaway(giveaway)
            if not result.get("finished"):
                await interaction.followup.send(
                    "That giveaway has already ended or is currently being processed.",
                    ephemeral=True,
                )
                return
            await interaction.followup.send(
                f"Giveaway **#{giveaway_id}** ended.",
                ephemeral=True,
            )

        self.tree.add_command(giveaway_group)

        shiritori_group = app_commands.Group(
            name="shiritori",
            description="Juega Shiritori en un hilo de Discord.",
        )

        @shiritori_group.command(name="iniciar", description="Inicia una partida oficial de Shiritori.")
        @app_commands.describe(palabra_inicial="Palabra inicial opcional para comenzar la cadena")
        async def shiritori_iniciar(
            interaction: discord.Interaction,
            palabra_inicial: str | None = None,
        ) -> None:
            await interaction.response.defer()
            if await self._block_for_maintenance(interaction):
                return
            permissions = getattr(interaction.user, "guild_permissions", None)
            if permissions is None or not permissions.manage_guild:
                await interaction.followup.send(
                    embed=self._embed(
                        title="Permiso requerido",
                        description="Solo el staff puede iniciar partidas oficiales de Shiritori.",
                        color=self.COLOR_ERROR,
                        interaction=interaction,
                    )
                )
                return
            if interaction.guild is None or not isinstance(interaction.channel, discord.TextChannel):
                await interaction.followup.send(
                    embed=self._embed(
                        title="Canal no compatible",
                        description="Inicia la partida desde un canal de texto del servidor.",
                        color=self.COLOR_WARNING,
                        interaction=interaction,
                    )
                )
                return
            if (
                self.settings.shiritori_channel_id
                and str(interaction.channel.id) != self.settings.shiritori_channel_id
            ):
                await interaction.followup.send(
                    embed=self._embed(
                        title="Canal incorrecto",
                        description=f"Las partidas solo pueden iniciarse en <#{self.settings.shiritori_channel_id}>.",
                        color=self.COLOR_WARNING,
                        interaction=interaction,
                    )
                )
                return

            active = await self.shiritori.active_game_for_parent(
                interaction.guild.id,
                interaction.channel.id,
            )
            if active:
                await interaction.followup.send(
                    embed=self._embed(
                        title="Ya hay una partida activa",
                        description=f"Continua jugando en <#{active['thread_id']}>.",
                        color=self.COLOR_WARNING,
                        interaction=interaction,
                    )
                )
                return

            thread = await interaction.channel.create_thread(
                name=f"Shiritori - {datetime.utcnow():%d-%m %H:%M}",
                type=discord.ChannelType.public_thread,
                auto_archive_duration=60,
                reason=f"Partida iniciada por {interaction.user}",
            )
            try:
                game = await self.shiritori.create_game(
                    interaction.guild.id,
                    interaction.channel.id,
                    thread.id,
                    interaction.user.id,
                    palabra_inicial,
                )
            except Exception:
                await thread.delete(reason="No se pudo registrar la partida de Shiritori")
                await interaction.followup.send(
                    embed=self._embed(
                        title="No pude iniciar Shiritori",
                        description="La partida no pudo registrarse. Revisa la palabra inicial e intenta de nuevo.",
                        color=self.COLOR_ERROR,
                        interaction=interaction,
                    )
                )
                return

            await thread.send(
                embed=discord.Embed(
                    title="Shiritori iniciado",
                    description=(
                        f"Palabra inicial: **{game['initial_word']}**\n"
                        f"La primera palabra debe comenzar con **{str(game['required_letter']).upper()}**.\n\n"
                        "Usa una sola palabra espanola de al menos 3 letras. "
                        "No se puede repetir palabra ni jugar dos turnos seguidos.\n"
                        f"El turno vence tras **{self.settings.shiritori_turn_seconds} segundos** sin una respuesta valida."
                    ),
                    color=self.COLOR_INFO,
                )
            )
            await interaction.followup.send(
                embed=self._embed(
                    title="Partida creada",
                    description=f"Shiritori esta listo en {thread.mention}.",
                    color=self.COLOR_SUCCESS,
                    interaction=interaction,
                )
            )

        @shiritori_group.command(name="estado", description="Muestra el estado de la partida actual.")
        async def shiritori_estado(interaction: discord.Interaction) -> None:
            await interaction.response.defer()
            if await self._block_for_maintenance(interaction):
                return
            if not isinstance(interaction.channel, discord.Thread):
                await interaction.followup.send(
                    embed=self._embed(
                        title="Fuera de una partida",
                        description="Usa este comando dentro de un hilo de Shiritori.",
                        color=self.COLOR_WARNING,
                        interaction=interaction,
                    )
                )
                return
            game = await self.shiritori.get_game(interaction.channel.id)
            if not game:
                await interaction.followup.send(
                    embed=self._embed(
                        title="Partida no encontrada",
                        description="Este hilo no pertenece a una partida de Shiritori.",
                        color=self.COLOR_WARNING,
                        interaction=interaction,
                    )
                )
                return
            remaining = max(
                self.settings.shiritori_turn_seconds
                - int((datetime.utcnow() - game["last_play_at"]).total_seconds()),
                0,
            )
            await interaction.followup.send(
                embed=self._embed(
                    title="Estado de Shiritori",
                    description=(
                        f"Estado: **{game['status']}**\n"
                        f"Ultima palabra: **{game['current_word']}**\n"
                        f"Siguiente letra: **{str(game['required_letter']).upper()}**\n"
                        f"Palabras validas: **{game['word_count']}**\n"
                        f"Tiempo restante: **{remaining} segundos**"
                    ),
                    color=self.COLOR_INFO,
                    interaction=interaction,
                )
            )

        @shiritori_group.command(name="terminar", description="Termina la partida actual.")
        async def shiritori_terminar(interaction: discord.Interaction) -> None:
            await interaction.response.defer()
            permissions = getattr(interaction.user, "guild_permissions", None)
            if permissions is None or not permissions.manage_guild:
                await interaction.followup.send(
                    embed=self._embed(
                        title="Permiso requerido",
                        description="Solo el staff puede terminar una partida.",
                        color=self.COLOR_ERROR,
                        interaction=interaction,
                    )
                )
                return
            if not isinstance(interaction.channel, discord.Thread):
                await interaction.followup.send(
                    embed=self._embed(
                        title="Fuera de una partida",
                        description="Usa este comando dentro del hilo que quieres terminar.",
                        color=self.COLOR_WARNING,
                        interaction=interaction,
                    )
                )
                return
            result = await self.shiritori.finish_game(interaction.channel.id, "staff")
            if not result.get("finished"):
                await interaction.followup.send(
                    embed=self._embed(
                        title="No hay partida activa",
                        description="La partida no existe o ya habia terminado.",
                        color=self.COLOR_WARNING,
                        interaction=interaction,
                    )
                )
                return
            await interaction.followup.send("Cerrando y calculando recompensas...")
            await self._announce_shiritori_finish(interaction.channel, result)

        @shiritori_group.command(name="ranking", description="Muestra el ranking de Shiritori.")
        async def shiritori_ranking(interaction: discord.Interaction) -> None:
            await interaction.response.defer()
            if await self._block_for_maintenance(interaction):
                return
            if interaction.guild is None:
                await interaction.followup.send("Este comando solo funciona dentro del servidor.")
                return
            rows = await self.shiritori.get_ranking(interaction.guild.id)
            if not rows:
                await interaction.followup.send(
                    embed=self._embed(
                        title="Ranking de Shiritori",
                        description="Todavia no hay partidas registradas.",
                        color=self.COLOR_WARNING,
                        interaction=interaction,
                    )
                )
                return
            lines = [
                (
                    f"**#{index} {row['discord_username']}** | "
                    f"{row['wins']} victorias | {row['valid_words']} palabras | "
                    f"{row['coins_earned']} VoryxCoins"
                )
                for index, row in enumerate(rows, start=1)
            ]
            await interaction.followup.send(
                embed=self._embed(
                    title="Ranking de Shiritori",
                    description="\n".join(lines),
                    color=self.COLOR_INFO,
                    interaction=interaction,
                )
            )

        @shiritori_group.command(name="reglas", description="Muestra las reglas y recompensas de Shiritori.")
        async def shiritori_reglas(interaction: discord.Interaction) -> None:
            if await self._block_for_maintenance(interaction):
                return
            await interaction.response.send_message(
                embed=self._embed(
                    title="Reglas de Shiritori",
                    description=(
                        "Cada palabra debe comenzar con la ultima letra de la anterior.\n"
                        "Solo se acepta una palabra espanola de al menos 3 letras.\n"
                        "No se repiten palabras ni usuarios en turnos consecutivos.\n"
                        f"El turno dura **{self.settings.shiritori_turn_seconds} segundos**.\n\n"
                        f"Con al menos **{self.settings.shiritori_min_players} jugadores**:\n"
                        f"- **{self.settings.shiritori_batch_reward} VoryxCoins** por cada "
                        f"**{self.settings.shiritori_words_per_reward} palabras validas**.\n"
                        f"- **{self.settings.shiritori_winner_reward} VoryxCoins** para el ganador.\n"
                        f"- Tope diario: **{self.settings.shiritori_daily_cap} VoryxCoins**."
                    ),
                    color=self.COLOR_INFO,
                    interaction=interaction,
                )
            )

        @shiritori_group.command(name="palabra", description="Acepta o bloquea una palabra del diccionario.")
        @app_commands.describe(accion="Accion administrativa", palabra="Palabra que quieres modificar")
        @app_commands.choices(
            accion=[
                app_commands.Choice(name="aceptar", value="accepted"),
                app_commands.Choice(name="bloquear", value="blocked"),
            ]
        )
        async def shiritori_palabra(
            interaction: discord.Interaction,
            accion: app_commands.Choice[str],
            palabra: str,
        ) -> None:
            await interaction.response.defer()
            permissions = getattr(interaction.user, "guild_permissions", None)
            if permissions is None or not permissions.manage_guild:
                await interaction.followup.send(
                    embed=self._embed(
                        title="Permiso requerido",
                        description="Solo el staff puede modificar el diccionario.",
                        color=self.COLOR_ERROR,
                        interaction=interaction,
                    )
                )
                return
            try:
                normalized = await self.shiritori.set_dictionary_word(
                    palabra,
                    accion.value,
                    interaction.user.id,
                )
            except ValueError:
                await interaction.followup.send(
                    embed=self._embed(
                        title="Palabra invalida",
                        description="Escribe una palabra de al menos 3 letras.",
                        color=self.COLOR_WARNING,
                        interaction=interaction,
                    )
                )
                return
            action_text = "aceptada" if accion.value == "accepted" else "bloqueada"
            await interaction.followup.send(
                embed=self._embed(
                    title="Diccionario actualizado",
                    description=f"`{normalized}` fue **{action_text}** para futuras partidas.",
                    color=self.COLOR_SUCCESS,
                    interaction=interaction,
                )
            )

        self.tree.add_command(shiritori_group)

        @self.tree.command(name="maintenance", description="Activa o desactiva el modo mantenimiento.")
        @app_commands.describe(modo="Usa on para habilitar bypass de pruebas, off para validacion normal")
        @app_commands.choices(
            modo=[
                app_commands.Choice(name="on", value="on"),
                app_commands.Choice(name="off", value="off"),
            ]
        )
        async def maintenance(interaction: discord.Interaction, modo: app_commands.Choice[str]) -> None:
            await interaction.response.defer()
            permissions = getattr(interaction.user, "guild_permissions", None)
            if permissions is None or not permissions.manage_guild:
                await interaction.followup.send(
                    embed=self._embed(
                        title="Permiso requerido",
                        description="Solo usuarios con permiso de administrar servidor pueden cambiar el modo mantenimiento.",
                        color=self.COLOR_ERROR,
                        interaction=interaction,
                    )
                )
                return

            enabled = modo.value == "on"
            await self._set_maintenance_mode(enabled)
            await interaction.followup.send(
                embed=self._embed(
                    title="Modo mantenimiento actualizado",
                    description=(
                        "El bypass de pruebas esta **activado**."
                        if enabled
                        else "El bypass de pruebas esta **desactivado**. Todos los usuarios pasan por validacion normal."
                    ),
                    color=self.COLOR_SUCCESS if enabled else self.COLOR_INFO,
                    interaction=interaction,
                )
            )

        @self.tree.command(name="addxp", description="Agrega XP de progreso a un usuario.")
        @app_commands.describe(
            usuario="Usuario que recibira XP",
            cantidad="Cantidad de XP a agregar",
            categoria="Donde aplicar el XP: chat, voz o ambas",
        )
        @app_commands.choices(
            categoria=[
                app_commands.Choice(name="chat", value="chat"),
                app_commands.Choice(name="voice", value="voice"),
                app_commands.Choice(name="both", value="both"),
            ]
        )
        async def addxp(
            interaction: discord.Interaction,
            usuario: discord.Member,
            cantidad: app_commands.Range[int, 1, 100000],
            categoria: app_commands.Choice[str],
        ) -> None:
            await interaction.response.defer()
            if await self._block_for_maintenance(interaction):
                return
            permissions = getattr(interaction.user, "guild_permissions", None)
            if permissions is None or not permissions.manage_guild:
                await interaction.followup.send(
                    embed=self._embed(
                        title="Permiso requerido",
                        description="Solo usuarios con permiso de administrar servidor pueden agregar XP.",
                        color=self.COLOR_ERROR,
                        interaction=interaction,
                    )
                )
                return

            account = await self.accounts.get_linked_account(usuario.id)
            if not account:
                await interaction.followup.send(
                    embed=self._embed(
                        title="Account not linked",
                        description=f"{usuario.mention} needs to link an account before receiving XP.",
                        color=self.COLOR_WARNING,
                        interaction=interaction,
                    )
                )
                return

            guild_id = interaction.guild.id if interaction.guild else 0
            channel_id = interaction.channel.id if interaction.channel else 0
            applied: list[str] = []
            if categoria.value in {"chat", "both"}:
                chat_progress = await self.message_rewards.add_xp(usuario.id, int(cantidad), guild_id, channel_id)
                applied.append(
                    f"Chat: **+{cantidad} XP** | Nivel **{chat_progress['level']}** | "
                    f"Total **{chat_progress['valid_message_count']}**"
                )
            if categoria.value in {"voice", "both"}:
                voice_progress = await self.voice_rewards.add_xp(usuario.id, int(cantidad), guild_id, channel_id)
                applied.append(
                    f"Voz: **+{cantidad} XP** | Nivel **{voice_progress['level']}** | "
                    f"Total **{voice_progress['valid_voice_minutes']} min**"
                )

            await interaction.followup.send(
                embed=self._embed(
                    title="XP agregado",
                    description=(
                        f"{usuario.mention} recibio XP de progreso.\n"
                        + "\n".join(applied)
                        + "\n\nEste XP no entrega VoryxCoins retroactivos."
                    ),
                    color=self.COLOR_SUCCESS,
                    interaction=interaction,
                )
            )

        @self.tree.command(name="resetprogress", description="Resetea progreso de un usuario por area.")
        @app_commands.describe(
            usuario="Usuario a resetear",
            area="Area que quieres resetear",
        )
        @app_commands.choices(
            area=[
                app_commands.Choice(name="chat", value="chat"),
                app_commands.Choice(name="voice", value="voice"),
                app_commands.Choice(name="daily", value="daily"),
                app_commands.Choice(name="qotd", value="qotd"),
                app_commands.Choice(name="shiritori", value="shiritori"),
                app_commands.Choice(name="link", value="link"),
                app_commands.Choice(name="all", value="all"),
            ]
        )
        async def resetprogress(
            interaction: discord.Interaction,
            usuario: discord.Member,
            area: app_commands.Choice[str],
        ) -> None:
            await interaction.response.defer()
            if await self._block_for_maintenance(interaction):
                return
            permissions = getattr(interaction.user, "guild_permissions", None)
            if permissions is None or not permissions.manage_guild:
                await interaction.followup.send(
                    embed=self._embed(
                        title="Permiso requerido",
                        description="Solo usuarios con permiso de administrar servidor pueden resetear progreso.",
                        color=self.COLOR_ERROR,
                        interaction=interaction,
                    )
                )
                return

            reset_items = await self._reset_user_area(usuario.id, area.value)
            if not reset_items:
                await interaction.followup.send(
                    embed=self._embed(
                        title="Nada para resetear",
                        description=f"No encontre datos para resetear en `{area.value}` para {usuario.mention}.",
                        color=self.COLOR_WARNING,
                        interaction=interaction,
                    )
                )
                return

            await interaction.followup.send(
                embed=self._embed(
                    title="Progreso reseteado",
                    description=f"{usuario.mention}: se reseteo **{', '.join(reset_items)}**.",
                    color=self.COLOR_SUCCESS,
                    interaction=interaction,
                )
            )

        @self.tree.command(name="leaderboard", description="Muestra el ranking de niveles y VoryxCoins.")
        @app_commands.describe(categoria="Ranking que quieres ver")
        @app_commands.choices(
            categoria=[
                app_commands.Choice(name="overall", value="overall"),
                app_commands.Choice(name="chat", value="chat"),
                app_commands.Choice(name="voice", value="voice"),
                app_commands.Choice(name="credits", value="credits"),
            ]
        )
        async def leaderboard(
            interaction: discord.Interaction,
            categoria: app_commands.Choice[str] | None = None,
        ) -> None:
            await interaction.response.defer()
            if await self._block_for_maintenance(interaction):
                return

            selected = categoria.value if categoria else "overall"
            rows = await self._fetch_leaderboard(selected)
            if not rows:
                await interaction.followup.send(
                    embed=self._embed(
                        title="Leaderboard",
                        description="Todavia no hay usuarios con progreso registrado.",
                        color=self.COLOR_WARNING,
                        interaction=interaction,
                    )
                )
                return

            await self._attach_total_credits(rows)
            try:
                card = self.leaderboard_cards.render(selected, rows)
            except Exception:
                await interaction.followup.send(
                    embed=self._embed(
                        title="No pude generar el leaderboard",
                        description="Los datos existen, pero no pude crear la imagen del ranking en este momento.",
                        color=self.COLOR_ERROR,
                        interaction=interaction,
                    )
                )
                return

            await interaction.followup.send(file=discord.File(card, filename="leaderboard.png"))

    def _embed(
        self,
        title: str,
        description: str,
        color: discord.Color,
        interaction: discord.Interaction,
    ) -> discord.Embed:
        return self._embed_for_user(title, description, color, interaction.user, "Requested by")

    def _embed_for_user(
        self,
        title: str,
        description: str,
        color: discord.Color,
        user: discord.abc.User,
        footer_prefix: str = "User",
    ) -> discord.Embed:
        embed = discord.Embed(title=title, description=description, color=color)
        embed.set_footer(text=f"{footer_prefix} {user.display_name}")
        avatar = user.display_avatar
        if avatar:
            embed.set_thumbnail(url=avatar.url)
        return embed

    async def send_panel_link_success(
        self,
        interaction: discord.Interaction,
        result: dict[str, Any],
    ) -> None:
        account = result.get("account") or {}
        panel_username = account.get("feather_username") or "your panel account"
        description = (
            f"`{panel_username}` was already linked to your Discord account."
            if result.get("already_linked")
            else (
                f"`{panel_username}` is now linked using the Discord account "
                "connected in VoryxHost Control Panel."
            )
        )
        await interaction.followup.send(
            embed=self._embed(
                title="Account linked",
                description=description,
                color=self.COLOR_SUCCESS,
                interaction=interaction,
            )
        )

    async def send_email_link_result(
        self,
        interaction: discord.Interaction,
        panel_username: str,
    ) -> None:
        try:
            result = await self.links.request_link(
                interaction.user.id,
                str(interaction.user),
                panel_username,
                self._maintenance_mode,
            )
        except Exception as exc:
            print(f"Email link request failed for {interaction.user.id}: {exc}")
            await self._send_interaction_message(
                interaction,
                embed=self._embed(
                    title="Could not send confirmation",
                    description=(
                        "There was a problem contacting VoryxHost Control Panel. "
                        "Try again later."
                    ),
                    color=self.COLOR_ERROR,
                    interaction=interaction,
                ),
            )
            return

        if result["ok"]:
            if result.get("bypass"):
                description = "Bypass applied. You can now use `/daily` and `/balance`."
            else:
                description = (
                    "A confirmation link was sent to your VoryxHost Control Panel email. "
                    "Open it and press **Confirm Link** to complete the Discord link."
                )
            await self._send_interaction_message(
                interaction,
                embed=self._embed(
                    title="Check your email",
                    description=description,
                    color=self.COLOR_INFO,
                    interaction=interaction,
                ),
            )
            return

        reason = result["reason"]
        if reason == "not_found":
            title = "Panel user not found"
            description = (
                "No VoryxHost Control Panel account was found with that username. "
                "Check the spelling and try again."
            )
        elif reason == "ambiguous":
            title = "Exact username required"
            description = (
                "That text matches multiple accounts. Enter the exact "
                "VoryxHost Control Panel username."
            )
        elif reason == "already_linked":
            title = "Account already linked"
            description = (
                "That VoryxHost Control Panel account is already linked to another "
                "Discord user."
            )
        else:
            title = "Could not start link"
            description = "The link request could not be created. Try again later."
        await self._send_interaction_message(
            interaction,
            embed=self._embed(
                title=title,
                description=description,
                color=self.COLOR_WARNING,
                interaction=interaction,
            ),
        )

    async def send_unlinked_account_message(
        self,
        interaction: discord.Interaction,
        reason: str,
    ) -> None:
        await interaction.followup.send(
            embed=self._embed(
                title="Account not linked",
                description=(
                    f"{interaction.user.mention}, {reason}.\n\n"
                    "Use `/link` after connecting Discord in VoryxHost Control Panel. "
                    "If you need help, press **Instructions**."
                ),
                color=self.COLOR_WARNING,
                interaction=interaction,
            ),
            view=AccountInstructionsView(self),
        )

    async def send_instruction_language_prompt(
        self,
        interaction: discord.Interaction,
    ) -> None:
        await self._send_interaction_message(
            interaction,
            embed=self._embed(
                title="Choose a language",
                description="Select the language for the account linking instructions.",
                color=self.COLOR_INFO,
                interaction=interaction,
            ),
            view=InstructionLanguageView(self),
        )

    async def send_link_instructions(
        self,
        interaction: discord.Interaction,
        language_code: str,
    ) -> None:
        title, description = self._link_instruction_text(language_code)
        await self._send_interaction_message(
            interaction,
            embed=self._embed(
                title=title,
                description=description,
                color=self.COLOR_INFO,
                interaction=interaction,
            ),
        )

    async def _send_interaction_message(
        self,
        interaction: discord.Interaction,
        *,
        embed: discord.Embed,
        view: discord.ui.View | None = None,
    ) -> None:
        if interaction.response.is_done():
            await interaction.followup.send(embed=embed, view=view)
        else:
            await interaction.response.send_message(embed=embed, view=view)

    def _link_instruction_text(self, language_code: str) -> tuple[str, str]:
        instructions = {
            "es": (
                "Instrucciones de vinculación",
                (
                    "1. Entra a VoryxHost Control Panel.\n"
                    "2. Abre la configuración de tu cuenta.\n"
                    "3. Conecta tu cuenta de Discord desde la opción de Discord.\n"
                    "4. Vuelve a este servidor y usa `/link`.\n\n"
                    "Si no puedes conectar Discord desde el panel, usa `/link`, presiona "
                    "**Use email verification** y escribe tu usuario del panel."
                ),
            ),
            "pt": (
                "Instruções de vinculação",
                (
                    "1. Entre no VoryxHost Control Panel.\n"
                    "2. Abra as configurações da sua conta.\n"
                    "3. Conecte sua conta do Discord pela opção de Discord.\n"
                    "4. Volte para este servidor e use `/link`.\n\n"
                    "Se não conseguir conectar o Discord pelo painel, use `/link`, pressione "
                    "**Use email verification** e escreva seu usuário do painel."
                ),
            ),
            "fr": (
                "Instructions de liaison",
                (
                    "1. Connectez-vous à VoryxHost Control Panel.\n"
                    "2. Ouvrez les paramètres de votre compte.\n"
                    "3. Connectez votre compte Discord avec l'option Discord.\n"
                    "4. Revenez sur ce serveur et utilisez `/link`.\n\n"
                    "Si vous ne pouvez pas connecter Discord depuis le panel, utilisez `/link`, "
                    "appuyez sur **Use email verification** et saisissez votre nom d'utilisateur."
                ),
            ),
            "de": (
                "Verknüpfungsanleitung",
                (
                    "1. Melde dich im VoryxHost Control Panel an.\n"
                    "2. Öffne deine Kontoeinstellungen.\n"
                    "3. Verbinde dein Discord-Konto über die Discord-Option.\n"
                    "4. Kehre zu diesem Server zurück und nutze `/link`.\n\n"
                    "Wenn Discord im Panel nicht verbunden werden kann, nutze `/link`, drücke "
                    "**Use email verification** und gib deinen Panel-Benutzernamen ein."
                ),
            ),
        }
        return instructions.get(
            language_code,
            (
                "Linking instructions",
                (
                    "1. Log in to VoryxHost Control Panel.\n"
                    "2. Open your account settings.\n"
                    "3. Connect your Discord account from the Discord option.\n"
                    "4. Return to this server and use `/link`.\n\n"
                    "If you cannot connect Discord from the panel, use `/link`, press "
                    "**Use email verification**, and enter your panel username."
                ),
            ),
        )

    def _has_recent_peer(self, message: discord.Message) -> bool:
        if any(not user.bot and user.id != message.author.id for user in message.mentions):
            return True

        if isinstance(message.reference, discord.MessageReference):
            resolved = message.reference.resolved
            if isinstance(resolved, discord.Message) and resolved.author.id != message.author.id:
                return not resolved.author.bot

        now = datetime.utcnow()
        recent_messages = self._recent_channel_messages.get(message.channel.id)
        if not recent_messages:
            return False
        cutoff = now - timedelta(minutes=10)
        while recent_messages and recent_messages[0][1] < cutoff:
            recent_messages.popleft()
        return any(user_id != message.author.id for user_id, _created_at in recent_messages)

    def _remember_channel_message(self, message: discord.Message) -> None:
        now = datetime.utcnow()
        recent_messages = self._recent_channel_messages.setdefault(message.channel.id, deque(maxlen=100))
        cutoff = now - timedelta(minutes=10)
        while recent_messages and recent_messages[0][1] < cutoff:
            recent_messages.popleft()
        recent_messages.append((message.author.id, now))

    async def _shiritori_expiration_loop(self) -> None:
        await self.wait_until_ready()
        while not self.is_closed():
            try:
                expired_games = await self.shiritori.get_expired_games()
                for game in expired_games:
                    result = await self.shiritori.finish_game(game["thread_id"], "timeout")
                    if not result.get("finished"):
                        continue
                    channel = self.get_channel(int(game["thread_id"]))
                    if channel is None:
                        try:
                            channel = await self.fetch_channel(int(game["thread_id"]))
                        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                            continue
                    if isinstance(channel, discord.Thread):
                        await self._announce_shiritori_finish(channel, result)
            except Exception:
                pass
            await asyncio.sleep(10)

    async def _announce_shiritori_finish(
        self,
        thread: discord.Thread,
        result: dict[str, Any],
    ) -> None:
        game = result["game"]
        reason_text = {
            "timeout": "La partida termino porque se agoto el tiempo.",
            "staff": "La partida fue terminada por el staff.",
        }.get(game.get("end_reason") or "", "La partida termino.")
        winner_id = result.get("winner_user_id")
        winner_text = f"<@{winner_id}>" if winner_id else "No hubo ganador"

        reward_lines = [
            f"<@{reward['discord_user_id']}>: **{reward['amount']} VoryxCoins**"
            for reward in result.get("rewards", [])
        ]
        if not result.get("rewards_enabled"):
            reward_text = (
                f"No se entregaron premios: se necesitan al menos "
                f"**{self.settings.shiritori_min_players} participantes distintos**."
            )
        elif reward_lines:
            reward_text = "**Recompensas**\n" + "\n".join(reward_lines)
        else:
            reward_text = "No hubo recompensas acreditables en esta partida."

        await thread.send(
            embed=discord.Embed(
                title="Shiritori finalizado",
                description=(
                    f"{reason_text}\n\n"
                    f"Ganador: **{winner_text}**\n"
                    f"Palabras validas: **{game['word_count']}**\n"
                    f"Participantes: **{result['participant_count']}**\n\n"
                    f"{reward_text}"
                ),
                color=self.COLOR_SUCCESS,
            )
        )
        try:
            await thread.edit(archived=True, locked=True, reason="Partida de Shiritori finalizada")
        except (discord.Forbidden, discord.HTTPException):
            pass

    async def _voice_reward_loop(self) -> None:
        await self.wait_until_ready()
        while not self.is_closed():
            await self._count_voice_rewards_once()
            await asyncio.sleep(60)

    async def _count_voice_rewards_once(self) -> None:
        allowed_channels = set(self.settings.voice_reward_channel_ids)
        bypass_ids = set(self.settings.activity_bypass_discord_ids) if self._maintenance_mode else set()
        for guild in self.guilds:
            for channel in guild.voice_channels:
                if str(channel.id) not in allowed_channels:
                    continue
                real_members = [member for member in channel.members if not member.bot]
                if self._maintenance_mode:
                    real_members = [member for member in real_members if self._is_bypass_user(member.id)]
                if len(real_members) < 2 and not any(str(member.id) in bypass_ids for member in real_members):
                    continue
                for member in real_members:
                    if member.voice is None:
                        continue
                    is_bypass = str(member.id) in bypass_ids
                    if not is_bypass and (member.voice.self_deaf or member.voice.deaf):
                        continue
                    account = await self.accounts.get_linked_account(member.id)
                    if not account:
                        continue
                    try:
                        result = await self.voice_rewards.record_minute(account, guild.id, channel.id)
                    except Exception:
                        continue
                    if result.get("rewarded"):
                        await channel.send(
                            embed=self._embed_for_user(
                                title="Recompensa por voz",
                                description=(
                                    f"{member.mention} gano **{result['amount']} VoryxCoins** "
                                    f"por estar activo en voz. Nivel de voz: **{result['level']}**."
                                ),
                                color=self.COLOR_SUCCESS,
                                user=member,
                            )
                        )

    async def handle_giveaway_entry(self, interaction: discord.Interaction) -> None:
        if interaction.message is None or interaction.guild is None:
            await interaction.response.send_message(
                "This button does not belong to a valid giveaway.",
                ephemeral=True,
            )
            return
        await interaction.response.defer(ephemeral=True)
        giveaway = await self.giveaways.get_by_message(interaction.message.id)
        if not giveaway or str(interaction.guild.id) != str(giveaway["guild_id"]):
            await interaction.followup.send(
                "This giveaway does not exist or is no longer available.",
                ephemeral=True,
            )
            return

        member = interaction.user
        if not isinstance(member, discord.Member):
            member = await interaction.guild.fetch_member(interaction.user.id)
        role_ids = {str(role.id) for role in member.roles}
        bypass = bool(role_ids.intersection(self.settings.giveaway_bypass_role_ids))
        required_role_id = giveaway.get("required_role_id")
        if required_role_id and str(required_role_id) not in role_ids and not bypass:
            await interaction.followup.send(
                f"You need the <@&{required_role_id}> role to enter.",
                ephemeral=True,
            )
            return

        result = await self.giveaways.enter(giveaway, member.id, bypass)
        reason = result.get("reason")
        if result.get("entered"):
            bypass_text = " Your bypass role was applied." if bypass else ""
            await interaction.followup.send(
                f"\N{WHITE HEAVY CHECK MARK} Entry registered. "
                f"There are **{result['entry_count']}** participants.{bypass_text}",
                ephemeral=True,
            )
            try:
                updated_giveaway = {
                    **giveaway,
                    "entry_count": int(result["entry_count"]),
                }
                await interaction.message.edit(
                    embed=self._giveaway_embed(
                        updated_giveaway,
                        guild=interaction.guild,
                    ),
                    view=GiveawayJoinView(self),
                )
            except discord.HTTPException:
                pass
            return

        messages = {
            "already_entered": "You are already entered in this giveaway.",
            "ended": "This giveaway has already ended.",
            "not_linked": "You must link your account with `/link` before entering.",
            "chat_level": (
                f"You need chat level **{result.get('required', 0)}**. "
                f"Your current level is **{result.get('current', 0)}**."
            ),
            "voice_level": (
                f"You need voice level **{result.get('required', 0)}**. "
                f"Your current level is **{result.get('current', 0)}**."
            ),
        }
        await interaction.followup.send(
            messages.get(str(reason), "You do not meet this giveaway's requirements."),
            ephemeral=True,
        )

    async def handle_giveaway_claim(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        result = await self.giveaways.claim_pending_reward(interaction.user.id)
        if not result.get("claimed"):
            await interaction.followup.send(
                "You do not have a claimable giveaway prize right now, or the claim window expired.",
                ephemeral=True,
            )
            return

        reward = result["reward"]
        await interaction.followup.send(
            (
                f"\N{WHITE HEAVY CHECK MARK} Claimed **{int(reward['amount']):,} VoryxCoins** "
                f"from giveaway **#{reward['giveaway_id']}**."
            ),
            ephemeral=True,
        )

    async def _giveaway_expiration_loop(self) -> None:
        await self.wait_until_ready()
        while not self.is_closed():
            try:
                for giveaway in await self.giveaways.get_expired():
                    await self._finalize_giveaway(giveaway)
                for claim in await self.giveaways.get_expired_claims():
                    await self._reroll_giveaway_claim(claim)
            except Exception as exc:
                print(f"Giveaway expiration loop failed: {exc}")
            await asyncio.sleep(15)

    async def _finalize_giveaway(self, giveaway: dict[str, Any]) -> dict[str, Any]:
        guild = self.get_guild(int(giveaway["guild_id"]))
        if guild is None:
            try:
                guild = await self.fetch_guild(int(giveaway["guild_id"]))
            except discord.HTTPException:
                return {"finished": False, "reason": "guild_unavailable"}

        eligible_entries: list[dict[str, Any]] = []
        for entry in await self.giveaways.entries(int(giveaway["id"])):
            try:
                member = guild.get_member(int(entry["discord_user_id"]))
                if member is None:
                    member = await guild.fetch_member(int(entry["discord_user_id"]))
            except discord.HTTPException:
                continue

            role_ids = {str(role.id) for role in member.roles}
            bypass = bool(role_ids.intersection(self.settings.giveaway_bypass_role_ids))
            required_role_id = giveaway.get("required_role_id")
            if required_role_id and str(required_role_id) not in role_ids and not bypass:
                continue
            eligibility = await self.giveaways.check_progress_requirements(
                giveaway,
                member.id,
                bypass,
            )
            if eligibility.get("eligible"):
                eligible_entries.append(
                    {
                        **entry,
                        "account": eligibility["account"],
                    }
                )

        winners = self.giveaways.choose_winners(
            eligible_entries,
            int(giveaway["winner_count"]),
        )
        result = await self.giveaways.finish(giveaway, winners)
        if not result.get("finished"):
            return result

        channel = self.get_channel(int(giveaway["channel_id"]))
        if channel is None:
            try:
                channel = await self.fetch_channel(int(giveaway["channel_id"]))
            except discord.HTTPException:
                channel = None

        winner_mentions = [
            f"<@{winner['discord_user_id']}>"
            for winner in result.get("winners", [])
        ]
        for winner in result.get("winners", []):
            await self._notify_giveaway_winner(winner)
        entry_count = await self.giveaways.entry_count(int(giveaway["id"]))
        ended_giveaway = {
            **giveaway,
            "status": "ended",
            "entry_count": entry_count,
            "eligible_count": len(eligible_entries),
        }
        if channel is not None and isinstance(channel, discord.abc.Messageable):
            try:
                message = await channel.fetch_message(int(giveaway["message_id"]))
                await message.edit(
                    embed=self._giveaway_embed(
                        ended_giveaway,
                        winner_mentions=winner_mentions,
                        guild=guild,
                    ),
                    view=GiveawayJoinView(self, disabled=True),
                )
            except discord.HTTPException:
                pass

            await channel.send(
                embed=self._giveaway_result_embed(
                    giveaway,
                    winner_mentions,
                    entry_count=entry_count,
                    eligible_count=len(eligible_entries),
                )
            )
        return result

    async def _notify_giveaway_winner(self, reward: dict[str, Any]) -> None:
        try:
            user = self.get_user(int(reward["discord_user_id"]))
            if user is None:
                user = await self.fetch_user(int(reward["discord_user_id"]))
            claim_expires_at = reward.get("claim_expires_at")
            timestamp = None
            if isinstance(claim_expires_at, datetime):
                expires = (
                    claim_expires_at
                    if claim_expires_at.tzinfo
                    else claim_expires_at.replace(tzinfo=timezone.utc)
                )
                timestamp = int(expires.timestamp())
            await user.send(
                embed=discord.Embed(
                    title="\N{PARTY POPPER} You won a giveaway!",
                    description=(
                        f"You won **{int(reward['amount']):,} VoryxCoins** in "
                        f"**{reward['title']}**.\n\n"
                        "Press **Claim prize** to receive it in VoryxHost Control Panel.\n"
                        + (
                            f"You must claim it before **<t:{timestamp}:R>**."
                            if timestamp
                            else "You must claim it within 4 hours."
                        )
                    ),
                    color=discord.Color.from_rgb(255, 193, 7),
                ),
                view=GiveawayClaimView(self),
            )
        except discord.HTTPException:
            pass

    async def _reroll_giveaway_claim(self, claim: dict[str, Any]) -> None:
        giveaway_id = int(claim["giveaway_id"])
        await self.giveaways.expire_claim(giveaway_id, str(claim["discord_user_id"]))

        guild = self.get_guild(int(claim["guild_id"]))
        if guild is None:
            try:
                guild = await self.fetch_guild(int(claim["guild_id"]))
            except discord.HTTPException:
                return

        excluded = await self.giveaways.previous_reward_user_ids(giveaway_id)
        eligible_entries: list[dict[str, Any]] = []
        for entry in await self.giveaways.entries(giveaway_id):
            if str(entry["discord_user_id"]) in excluded:
                continue
            try:
                member = guild.get_member(int(entry["discord_user_id"]))
                if member is None:
                    member = await guild.fetch_member(int(entry["discord_user_id"]))
            except discord.HTTPException:
                continue

            role_ids = {str(role.id) for role in member.roles}
            bypass = bool(role_ids.intersection(self.settings.giveaway_bypass_role_ids))
            required_role_id = claim.get("required_role_id")
            if required_role_id and str(required_role_id) not in role_ids and not bypass:
                continue
            eligibility = await self.giveaways.check_progress_requirements(
                claim,
                member.id,
                bypass,
            )
            if eligibility.get("eligible"):
                eligible_entries.append({**entry, "account": eligibility["account"]})

        replacement = self.giveaways.choose_winners(eligible_entries, 1)
        if not replacement:
            return
        reward = await self.giveaways.create_reroll_claim(claim, replacement[0])
        if reward:
            await self._notify_giveaway_winner(reward)

    def _giveaway_result_embed(
        self,
        giveaway: dict[str, Any],
        winner_mentions: list[str],
        *,
        entry_count: int,
        eligible_count: int,
    ) -> discord.Embed:
        if winner_mentions:
            winners = "\n".join(
                f"\N{FIRST PLACE MEDAL} {mention}"
                for mention in winner_mentions
            )
            embed = discord.Embed(
                title="\N{PARTY POPPER} We have a winner!",
                description=(
                    f"The **{giveaway['title']}** giveaway has ended.\n\n"
                    f"{winners}"
                ),
                color=discord.Color.from_rgb(255, 193, 7),
            )
            embed.add_field(
                name="\N{MONEY BAG} Prize",
                value=f"**{int(giveaway['prize_amount']):,} VoryxCoins** per winner",
                inline=False,
            )
            embed.add_field(
                name="\N{INBOX TRAY} Claim required",
                value=(
                    "Winners received a DM and have **4 hours** to claim. "
                    "Unclaimed prizes are automatically rerolled."
                ),
                inline=False,
            )
        else:
            embed = discord.Embed(
                title="\N{CHEQUERED FLAG} Giveaway ended",
                description=(
                    f"The **{giveaway['title']}** giveaway ended without "
                    "eligible participants."
                ),
                color=discord.Color.from_rgb(87, 94, 101),
            )

        embed.add_field(
            name="\N{BAR CHART} Participation",
            value=(
                f"Entries: **{entry_count}**\n"
                f"Eligible at closing: **{eligible_count}**"
            ),
            inline=False,
        )
        embed.set_footer(
            text=f"VoryxRewards Giveaways | Giveaway #{giveaway['id']}"
        )
        return embed

    def _giveaway_embed(
        self,
        giveaway: dict[str, Any],
        winner_mentions: list[str] | None = None,
        guild: discord.Guild | None = None,
    ) -> discord.Embed:
        ends_at = giveaway["ends_at"]
        if isinstance(ends_at, datetime):
            utc_ends_at = ends_at if ends_at.tzinfo else ends_at.replace(tzinfo=timezone.utc)
            timestamp = int(utc_ends_at.timestamp())
        else:
            timestamp = 0
        ended = giveaway.get("status") != "active"
        entry_count = int(giveaway.get("entry_count", 0))
        giveaway_id = giveaway.get("id")
        embed = discord.Embed(
            title=(
                f"\N{TROPHY} {giveaway['title']}"
                if not ended
                else f"\N{CHEQUERED FLAG} {giveaway['title']}"
            ),
            color=(
                discord.Color.from_rgb(88, 101, 242)
                if not ended
                else discord.Color.from_rgb(87, 94, 101)
            ),
        )
        embed.set_author(
            name="VoryxRewards Giveaways",
            icon_url=self.user.display_avatar.url if self.user else None,
        )
        embed.add_field(
            name="\N{MONEY BAG} Prize",
            value=f"**{int(giveaway['prize_amount']):,} VoryxCoins**",
            inline=True,
        )
        embed.add_field(
            name="\N{TROPHY} Winners",
            value=f"**{giveaway['winner_count']}**",
            inline=True,
        )
        embed.add_field(
            name="\N{BUSTS IN SILHOUETTE} Participants",
            value=f"**{entry_count}**",
            inline=True,
        )
        requirements = []
        if int(giveaway["min_chat_level"]) > 0:
            requirements.append(
                f"\N{SPEECH BALLOON} Chat level **{giveaway['min_chat_level']}+**"
            )
        if int(giveaway["min_voice_level"]) > 0:
            requirements.append(
                f"\N{SPEAKER WITH THREE SOUND WAVES} Voice level **{giveaway['min_voice_level']}+**"
            )
        if giveaway.get("required_role_id"):
            required_role = (
                guild.get_role(int(giveaway["required_role_id"]))
                if guild is not None
                else None
            )
            requirements.append(
                f"\N{LABEL} Required role: {required_role.mention}"
                if required_role
                else "\N{WARNING SIGN} The required role no longer exists"
            )
        if requirements:
            embed.add_field(
                name="\N{CLIPBOARD} Entry requirements",
                value="\n".join(requirements),
                inline=False,
            )
        if ended:
            embed.add_field(
                name="\N{FIRST PLACE MEDAL} Results",
                value=(
                    "\n".join(
                        f"\N{SMALL ORANGE DIAMOND} {mention}"
                        for mention in (winner_mentions or [])
                    )
                    or "There were no eligible participants."
                ),
                inline=False,
            )
            embed.add_field(
                name="\N{BAR CHART} Summary",
                value=(
                    f"Participants: **{entry_count}**\n"
                    f"Eligible at closing: **{giveaway.get('eligible_count', 0)}**"
                ),
                inline=False,
            )
            embed.set_footer(
                text=f"Giveaway #{giveaway_id or '?'} ended | Winners must claim by DM"
            )
        else:
            embed.add_field(
                name="\N{ALARM CLOCK} Time remaining",
                value=(
                    f"Ends **<t:{timestamp}:R>**\n<t:{timestamp}:F>"
                    if timestamp
                    else "Date pending"
                ),
                inline=False,
            )
            embed.add_field(
                name="\N{PARTY POPPER} How to enter",
                value=(
                    "Click the button below. Winners must claim their prize by DM "
                    "within 4 hours."
                ),
                inline=False,
            )
            embed.set_footer(
                text=f"Giveaway #{giveaway_id or '?'} | Prize claim required after winning"
            )
        return embed

    def _parse_duration(self, raw_duration: str) -> timedelta:
        compact = raw_duration.strip().lower().replace(" ", "")
        matches = re.findall(r"(\d+)([smhd])", compact)
        if not matches or "".join(f"{amount}{unit}" for amount, unit in matches) != compact:
            raise ValueError("Use a duration like `30m`, `2h`, `1d12h`, or `45s`.")

        seconds = 0
        multipliers = {"s": 1, "m": 60, "h": 3600, "d": 86400}
        for amount, unit in matches:
            seconds += int(amount) * multipliers[unit]
        if seconds < 10:
            raise ValueError("Giveaway duration must be at least 10 seconds.")
        if seconds > 60 * 60 * 24 * 30:
            raise ValueError("Giveaway duration cannot be longer than 30 days.")
        return timedelta(seconds=seconds)

    async def _load_maintenance_mode(self) -> bool:
        row = await self.db.fetch_one(
            "SELECT setting_value FROM bot_settings WHERE setting_key = 'maintenance_mode'"
        )
        return bool(row and str(row["setting_value"]).lower() == "on")

    async def _set_maintenance_mode(self, enabled: bool) -> None:
        value = "on" if enabled else "off"
        await self.db.execute(
            """
            INSERT INTO bot_settings (setting_key, setting_value)
            VALUES ('maintenance_mode', %s)
            ON DUPLICATE KEY UPDATE setting_value = VALUES(setting_value)
            """,
            (value,),
        )
        self._maintenance_mode = enabled

    async def _sync_app_commands(self) -> None:
        if self.settings.discord_guild_id:
            guild = discord.Object(id=int(self.settings.discord_guild_id))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
            return
        await self.tree.sync()

    async def _reset_user_area(self, user_id: int, area: str) -> list[str]:
        discord_user_id = str(user_id)
        reset_items: list[str] = []

        if area in {"chat", "all"}:
            rows = await self.db.execute(
                "DELETE FROM message_reward_stats WHERE discord_user_id = %s",
                (discord_user_id,),
            )
            if rows:
                reset_items.append("chat")

        if area in {"voice", "all"}:
            rows = await self.db.execute(
                "DELETE FROM voice_reward_stats WHERE discord_user_id = %s",
                (discord_user_id,),
            )
            if rows:
                reset_items.append("voice")

        if area in {"daily", "all"}:
            rows = await self.db.execute(
                "DELETE FROM daily_rewards WHERE discord_user_id = %s",
                (discord_user_id,),
            )
            if rows:
                reset_items.append("daily")

        if area in {"qotd", "all"}:
            rows = await self.db.execute(
                "DELETE FROM qotd_rewards WHERE discord_user_id = %s",
                (discord_user_id,),
            )
            if rows:
                reset_items.append("qotd")

        if area in {"shiritori", "all"}:
            stats_rows = await self.db.execute(
                "DELETE FROM shiritori_stats WHERE discord_user_id = %s",
                (discord_user_id,),
            )
            daily_rows = await self.db.execute(
                "DELETE FROM shiritori_daily_rewards WHERE discord_user_id = %s",
                (discord_user_id,),
            )
            reward_rows = await self.db.execute(
                "DELETE FROM shiritori_game_rewards WHERE discord_user_id = %s",
                (discord_user_id,),
            )
            if stats_rows or daily_rows or reward_rows:
                reset_items.append("shiritori")

        if area in {"link", "all"}:
            request_rows = await self.db.execute(
                "DELETE FROM link_requests WHERE discord_user_id = %s",
                (discord_user_id,),
            )
            account_rows = await self.db.execute(
                "DELETE FROM linked_accounts WHERE discord_user_id = %s",
                (discord_user_id,),
            )
            if request_rows or account_rows:
                reset_items.append("link")

        return reset_items

    async def _fetch_leaderboard(self, category: str) -> list[dict[str, Any]]:
        order_by = {
            "chat": "chat_level DESC, chat_xp DESC, credits DESC",
            "voice": "voice_level DESC, voice_xp DESC, credits DESC",
            "credits": "credits DESC, chat_level DESC, voice_level DESC",
            "overall": "(chat_level + voice_level) DESC, (chat_xp + voice_xp) DESC, credits DESC",
        }.get(category, "(chat_level + voice_level) DESC, (chat_xp + voice_xp) DESC, credits DESC")

        return await self.db.fetch_all(
            f"""
            SELECT
              linked_accounts.discord_user_id,
              linked_accounts.discord_username,
              linked_accounts.feather_username,
              linked_accounts.feather_user_id,
              COALESCE(message_reward_stats.level, 0) AS chat_level,
              COALESCE(message_reward_stats.valid_message_count, 0) AS chat_xp,
              COALESCE(voice_reward_stats.level, 0) AS voice_level,
              COALESCE(voice_reward_stats.valid_voice_minutes, 0) AS voice_xp,
              COALESCE(SUM(CASE WHEN credit_ledger.status = 'sent' THEN credit_ledger.amount ELSE 0 END), 0) AS credits
            FROM linked_accounts
            LEFT JOIN message_reward_stats
              ON message_reward_stats.discord_user_id = linked_accounts.discord_user_id
            LEFT JOIN voice_reward_stats
              ON voice_reward_stats.discord_user_id = linked_accounts.discord_user_id
            LEFT JOIN credit_ledger
              ON credit_ledger.discord_user_id = linked_accounts.discord_user_id
            GROUP BY
              linked_accounts.discord_user_id,
              linked_accounts.discord_username,
              linked_accounts.feather_username,
              linked_accounts.feather_user_id,
              message_reward_stats.level,
              message_reward_stats.valid_message_count,
              voice_reward_stats.level,
              voice_reward_stats.valid_voice_minutes
            ORDER BY {order_by}
            LIMIT 10
            """
        )

    async def _attach_total_credits(self, rows: list[dict[str, Any]]) -> None:
        for row in rows:
            try:
                data = await self.featherpanel.get_user_credits(int(row["feather_user_id"]))
                credits = self._extract_credits(data)
                row["total_credits"] = int(float(str(credits).replace(",", ""))) if credits is not None else None
            except Exception:
                row["total_credits"] = None

    def _is_bypass_user(self, user_id: int) -> bool:
        return str(user_id) in self.settings.activity_bypass_discord_ids or str(user_id) in self.settings.link_bypass_discord_ids

    async def _block_for_maintenance(self, interaction: discord.Interaction) -> bool:
        if not self._maintenance_mode or self._is_bypass_user(interaction.user.id):
            return False
        embed = self._embed(
            title="Modo mantenimiento",
            description="VoryxRewards esta temporalmente en mantenimiento. Intenta de nuevo mas tarde.",
            color=self.COLOR_WARNING,
            interaction=interaction,
        )
        if interaction.response.is_done():
            await interaction.followup.send(embed=embed)
        else:
            await interaction.response.send_message(embed=embed)
        return True

    def _progress_bar(self, percent: int, size: int = 18) -> str:
        clamped = max(0, min(percent, 100))
        filled = round((clamped / 100) * size)
        return "[" + ("=" * filled) + ("-" * (size - filled)) + "]"

    async def _download_avatar(self, user: discord.abc.User) -> bytes | None:
        try:
            return await user.display_avatar.replace(size=256).read()
        except Exception:
            return None

    def _format_chat_progress(self, progress: dict[str, Any]) -> str:
        level_bar = self._progress_bar(progress["level_percent"])
        if progress["is_max_level"]:
            level_line = f"Nivel de chat **{progress['level']}** `MAX`"
            next_level_line = "Ya llegaste al nivel maximo de chat configurado."
        else:
            level_line = f"Nivel de chat **{progress['level']}** -> **{progress['next_level']}**"
            next_level_line = (
                f"Faltan **{progress['messages_until_level']}** mensajes validos "
                "para subir de nivel de chat."
            )
        return (
            f"**Chat**\n"
            f"{level_line}\n"
            f"`{progress['level']}` {level_bar} `{progress['next_level']}`\n"
            f"Progreso: **{progress['level_progress']} / {progress['level_size']} mensajes** "
            f"({progress['level_percent']}%)\n"
            f"{next_level_line}\n"
            f"Mensajes validos totales: **{progress['valid_message_count']}**\n"
            f"Proxima recompensa: **{progress['reward_amount']} VoryxCoins**\n"
            f"Faltan **{progress['messages_until_reward']}** mensajes validos para el siguiente pago."
        )

    def _format_voice_progress(self, progress: dict[str, Any]) -> str:
        level_bar = self._progress_bar(progress["level_percent"])
        if progress["is_max_level"]:
            level_line = f"Nivel de voz **{progress['level']}** `MAX`"
            next_level_line = "Ya llegaste al nivel maximo de voz configurado."
        else:
            level_line = f"Nivel de voz **{progress['level']}** -> **{progress['next_level']}**"
            next_level_line = (
                f"Faltan **{progress['minutes_until_level']}** minutos validos "
                "para subir de nivel de voz."
            )
        return (
            f"**Voz**\n"
            f"{level_line}\n"
            f"`{progress['level']}` {level_bar} `{progress['next_level']}`\n"
            f"Progreso: **{progress['level_progress']} / {progress['level_size_minutes']} min** "
            f"({progress['level_percent']}%)\n"
            f"{next_level_line}\n"
            f"Minutos validos totales: **{progress['valid_voice_minutes']}**\n"
            f"Proxima recompensa: **{progress['reward_amount']} VoryxCoins**\n"
            f"Faltan **{progress['minutes_until_reward']}** minutos validos para el siguiente pago."
        )

    def _extract_credits(self, data: dict[str, Any]) -> str | None:
        candidates: list[Any] = [data.get("credits"), data.get("balance")]
        nested = data.get("data")
        if isinstance(nested, dict):
            candidates.extend(
                [
                    nested.get("credits"),
                    nested.get("credits_formatted"),
                    nested.get("balance"),
                ]
            )

        for candidate in candidates:
            if candidate is not None:
                return str(candidate)
        return None
