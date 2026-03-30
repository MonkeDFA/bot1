import json
import os
import random
import re
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import discord
from discord import app_commands
from discord.ext import commands, tasks


DATA_FILE = Path("shop_data.json")

DEFAULT_SHOP_NAME = "Spooky's Shop"
DEFAULT_CURRENCY_SYMBOL = "₪"
DEFAULT_TICKET_IMAGE_URL = "https://cdn.discordapp.com/embed/avatars/0.png"
DEFAULT_TICKET_CATEGORIES = [
    {"key": "materials", "label": "קניית חומרים/פאקגים/נשקים", "emoji": "💸"},
    {"key": "staff_req", "label": "בקשה לצוות טיקטים", "emoji": "🤕"},
    {"key": "prize", "label": "זכייה", "emoji": "🏆"},
    {"key": "question", "label": "שאלה", "emoji": "❓"},
]

DEFAULT_PANEL_TITLE = "Spooky's Bots - יצירת טיקט"
DEFAULT_PANEL_DESCRIPTION = (
    "ברוכים הבאים למערכת הטיקטים! לפניכם מספר קטגוריות - "
    "אנא בחרו את הקטגוריה המתאימה ביותר לפנייתכם."
)
DEFAULT_PANEL_FOOTER = "Powered by Spooky"
DEFAULT_WELCOME_NAME = DEFAULT_SHOP_NAME
DEFAULT_VERIFY_DESCRIPTION = "בכדי להשלים את האימות נא ללחוץ על הכפתור למטה"
DEFAULT_VERIFY_BUTTON_LABEL = "אימות"
DEFAULT_GIVEAWAY_BUTTON_LABEL = "🎉 השתתפות בהגרלה"


def default_ticket_settings() -> Dict[str, object]:
    return {
        "staff_role_id": None,
        "category_id": None,
        "panel_channel_id": None,
        "image_url": DEFAULT_TICKET_IMAGE_URL,
        "panel_title": DEFAULT_PANEL_TITLE,
        "panel_description": DEFAULT_PANEL_DESCRIPTION,
        "panel_footer": DEFAULT_PANEL_FOOTER,
    }


def default_ticket_categories() -> List[Dict[str, str]]:
    return [dict(item) for item in DEFAULT_TICKET_CATEGORIES]


def default_welcome_settings() -> Dict[str, object]:
    return {
        "enabled": True,
        "name": DEFAULT_WELCOME_NAME,
        "channel_id": None,
    }


def default_verify_settings() -> Dict[str, object]:
    return {
        "enabled": True,
        "name": DEFAULT_SHOP_NAME,
        "verified_role_id": None,
        "panel_channel_id": None,
        "description": DEFAULT_VERIFY_DESCRIPTION,
        "button_label": DEFAULT_VERIFY_BUTTON_LABEL,
    }


def default_log_settings() -> Dict[str, object]:
    return {
        "category_id": None,
        "verify_log_channel_id": None,
        "ticket_log_channel_id": None,
        "member_log_channel_id": None,
    }


def default_invite_settings() -> Dict[str, object]:
    return {
        "enabled": True,
        "channel_id": None,
    }


# ──────────────────────────────────────────────
# Drop system defaults
# ──────────────────────────────────────────────

def default_drop_settings() -> Dict[str, object]:
    return {
        "drop_log_channel_id": None,
    }


# Sentinel: caller did not supply this field — do not modify it in storage
_UNSET = object()


@dataclass
class Material:
    name: str
    price: float
    emoji: str = ""

    def display_name(self) -> str:
        return f"{self.emoji} {self.name}".strip()


class ShopStorage:
    def __init__(self, file_path: Path):
        self.file_path = file_path
        self.data = self._load()

    def _load(self) -> Dict:
        if not self.file_path.exists():
            return {"guilds": {}}

        try:
            with self.file_path.open("r", encoding="utf-8") as f:
                content = json.load(f)
                if "guilds" not in content:
                    content["guilds"] = {}
                return content
        except (json.JSONDecodeError, OSError):
            return {"guilds": {}}

    def save(self) -> None:
        with self.file_path.open("w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2, ensure_ascii=False)

    def _guild_bucket(self, guild_id: int) -> Dict:
        gid = str(guild_id)
        guilds = self.data.setdefault("guilds", {})
        if gid not in guilds:
            guilds[gid] = {
                "materials": [],
                "carts": {},
                "giveaways": {},
                "drops": {},
                "invite_tracking": {
                    "member_invites": {},
                    "member_inviter": {},
                },
                "settings": {
                    "shop_name": DEFAULT_SHOP_NAME,
                    "currency_symbol": DEFAULT_CURRENCY_SYMBOL,
                    "cart_public": True,
                    "ticket_settings": default_ticket_settings(),
                    "ticket_categories": default_ticket_categories(),
                    "welcome_settings": default_welcome_settings(),
                    "verify_settings": default_verify_settings(),
                    "log_settings": default_log_settings(),
                    "invite_settings": default_invite_settings(),
                },
            }
        else:
            settings = guilds[gid].setdefault("settings", {})
            settings.setdefault("shop_name", DEFAULT_SHOP_NAME)
            settings.setdefault("currency_symbol", DEFAULT_CURRENCY_SYMBOL)
            settings.setdefault("cart_public", True)
            settings.setdefault("ticket_settings", default_ticket_settings())
            settings.setdefault("ticket_categories", default_ticket_categories())
            settings.setdefault("welcome_settings", default_welcome_settings())
            settings.setdefault("verify_settings", default_verify_settings())
            settings.setdefault("log_settings", default_log_settings())
            settings.setdefault("invite_settings", default_invite_settings())
            guilds[gid].setdefault("giveaways", {})
            guilds[gid].setdefault("drops", {})
            guilds[gid].setdefault("invite_tracking", {"member_invites": {}, "member_inviter": {}})

            ticket_settings = settings.get("ticket_settings")
            if not isinstance(ticket_settings, dict):
                settings["ticket_settings"] = default_ticket_settings()
            else:
                for key, value in default_ticket_settings().items():
                    ticket_settings.setdefault(key, value)

            ticket_categories = settings.get("ticket_categories")
            if not isinstance(ticket_categories, list) or not ticket_categories:
                settings["ticket_categories"] = default_ticket_categories()

            welcome_settings = settings.get("welcome_settings")
            if not isinstance(welcome_settings, dict):
                settings["welcome_settings"] = default_welcome_settings()
            else:
                for key, value in default_welcome_settings().items():
                    welcome_settings.setdefault(key, value)

            verify_settings = settings.get("verify_settings")
            if not isinstance(verify_settings, dict):
                settings["verify_settings"] = default_verify_settings()
            else:
                for key, value in default_verify_settings().items():
                    verify_settings.setdefault(key, value)

            log_settings = settings.get("log_settings")
            if not isinstance(log_settings, dict):
                settings["log_settings"] = default_log_settings()
            else:
                for key, value in default_log_settings().items():
                    log_settings.setdefault(key, value)

            invite_settings = settings.get("invite_settings")
            if not isinstance(invite_settings, dict):
                settings["invite_settings"] = default_invite_settings()
            else:
                for key, value in default_invite_settings().items():
                    invite_settings.setdefault(key, value)

            invite_tracking = guilds[gid].get("invite_tracking")
            if not isinstance(invite_tracking, dict):
                guilds[gid]["invite_tracking"] = {"member_invites": {}, "member_inviter": {}}
            else:
                invite_tracking.setdefault("member_invites", {})
                invite_tracking.setdefault("member_inviter", {})
        return guilds[gid]

    def get_settings(self, guild_id: int) -> Dict[str, object]:
        guild = self._guild_bucket(guild_id)
        return guild.get("settings", {})

    def get_ticket_settings(self, guild_id: int) -> Dict[str, object]:
        settings = self.get_settings(guild_id)
        ticket_settings = settings.get("ticket_settings")
        if not isinstance(ticket_settings, dict):
            ticket_settings = default_ticket_settings()
            settings["ticket_settings"] = ticket_settings
            self.save()
        return ticket_settings

    def get_ticket_categories(self, guild_id: int) -> List[Dict[str, str]]:
        settings = self.get_settings(guild_id)
        categories = settings.get("ticket_categories")
        if not isinstance(categories, list) or not categories:
            categories = default_ticket_categories()
            settings["ticket_categories"] = categories
            self.save()
        return categories

    def get_welcome_settings(self, guild_id: int) -> Dict[str, object]:
        settings = self.get_settings(guild_id)
        welcome_settings = settings.get("welcome_settings")
        if not isinstance(welcome_settings, dict):
            welcome_settings = default_welcome_settings()
            settings["welcome_settings"] = welcome_settings
            self.save()
        return welcome_settings

    def get_verify_settings(self, guild_id: int) -> Dict[str, object]:
        settings = self.get_settings(guild_id)
        verify_settings = settings.get("verify_settings")
        if not isinstance(verify_settings, dict):
            verify_settings = default_verify_settings()
            settings["verify_settings"] = verify_settings
            self.save()
        return verify_settings

    def get_log_settings(self, guild_id: int) -> Dict[str, object]:
        settings = self.get_settings(guild_id)
        log_settings = settings.get("log_settings")
        if not isinstance(log_settings, dict):
            log_settings = default_log_settings()
            settings["log_settings"] = log_settings
            self.save()
        return log_settings

    def get_invite_settings(self, guild_id: int) -> Dict[str, object]:
        settings = self.get_settings(guild_id)
        invite_settings = settings.get("invite_settings")
        if not isinstance(invite_settings, dict):
            invite_settings = default_invite_settings()
            settings["invite_settings"] = invite_settings
            self.save()
        return invite_settings

    def add_or_update_ticket_category(self, guild_id: int, *, key: str, label: str, emoji: str = "") -> Tuple[bool, Dict[str, str]]:
        guild = self._guild_bucket(guild_id)
        settings = guild.setdefault("settings", {})
        categories = settings.setdefault("ticket_categories", default_ticket_categories())

        normalized_key = normalize_ticket_key(key)
        category = {
            "key": normalized_key,
            "label": label[:100],
            "emoji": emoji[:10],
        }

        for index, existing in enumerate(categories):
            if str(existing.get("key", "")).lower() == normalized_key:
                categories[index] = category
                settings["ticket_categories"] = categories
                guild["settings"] = settings
                self.save()
                return True, category

        if len(categories) >= 25:
            raise ValueError("max_ticket_categories_reached")

        categories.append(category)
        settings["ticket_categories"] = categories
        guild["settings"] = settings
        self.save()
        return False, category

    def remove_ticket_category(self, guild_id: int, key: str) -> bool:
        guild = self._guild_bucket(guild_id)
        settings = guild.setdefault("settings", {})
        categories = settings.setdefault("ticket_categories", default_ticket_categories())
        normalized_key = normalize_ticket_key(key)

        original_len = len(categories)
        categories = [item for item in categories if str(item.get("key", "")).lower() != normalized_key]
        if len(categories) == original_len:
            return False

        if not categories:
            categories = default_ticket_categories()

        settings["ticket_categories"] = categories
        guild["settings"] = settings
        self.save()
        return True

    def reset_ticket_categories(self, guild_id: int) -> None:
        guild = self._guild_bucket(guild_id)
        settings = guild.setdefault("settings", {})
        settings["ticket_categories"] = default_ticket_categories()
        guild["settings"] = settings
        self.save()

    def update_ticket_settings(
        self,
        guild_id: int,
        *,
        staff_role_id: object = _UNSET,
        category_id: object = _UNSET,
        panel_channel_id: object = _UNSET,
        image_url: object = _UNSET,
        panel_title: object = _UNSET,
        panel_description: object = _UNSET,
        panel_footer: object = _UNSET,
    ) -> None:
        guild = self._guild_bucket(guild_id)
        settings = guild.setdefault("settings", {})
        ticket_settings = settings.setdefault("ticket_settings", default_ticket_settings())

        if staff_role_id is not _UNSET:
            ticket_settings["staff_role_id"] = staff_role_id
        if category_id is not _UNSET:
            ticket_settings["category_id"] = category_id
        if panel_channel_id is not _UNSET:
            ticket_settings["panel_channel_id"] = panel_channel_id
        if image_url is not _UNSET:
            ticket_settings["image_url"] = image_url
        if panel_title is not _UNSET:
            ticket_settings["panel_title"] = panel_title[:256] if isinstance(panel_title, str) else panel_title
        if panel_description is not _UNSET:
            ticket_settings["panel_description"] = panel_description[:4096] if isinstance(panel_description, str) else panel_description
        if panel_footer is not _UNSET:
            ticket_settings["panel_footer"] = panel_footer[:2048] if isinstance(panel_footer, str) else panel_footer

        settings["ticket_settings"] = ticket_settings
        guild["settings"] = settings
        self.save()

    def update_welcome_settings(
        self,
        guild_id: int,
        *,
        enabled: object = _UNSET,
        name: object = _UNSET,
        channel_id: object = _UNSET,
    ) -> None:
        guild = self._guild_bucket(guild_id)
        settings = guild.setdefault("settings", {})
        welcome_settings = settings.setdefault("welcome_settings", default_welcome_settings())

        if enabled is not _UNSET:
            welcome_settings["enabled"] = bool(enabled)
        if name is not _UNSET:
            welcome_settings["name"] = name[:80] if isinstance(name, str) else name
        if channel_id is not _UNSET:
            welcome_settings["channel_id"] = channel_id

        settings["welcome_settings"] = welcome_settings
        guild["settings"] = settings
        self.save()

    def update_verify_settings(
        self,
        guild_id: int,
        *,
        enabled: object = _UNSET,
        name: object = _UNSET,
        verified_role_id: object = _UNSET,
        panel_channel_id: object = _UNSET,
        description: object = _UNSET,
        button_label: object = _UNSET,
    ) -> None:
        guild = self._guild_bucket(guild_id)
        settings = guild.setdefault("settings", {})
        verify_settings = settings.setdefault("verify_settings", default_verify_settings())

        if enabled is not _UNSET:
            verify_settings["enabled"] = bool(enabled)
        if name is not _UNSET:
            verify_settings["name"] = name[:80] if isinstance(name, str) else name
        if verified_role_id is not _UNSET:
            verify_settings["verified_role_id"] = verified_role_id
        if panel_channel_id is not _UNSET:
            verify_settings["panel_channel_id"] = panel_channel_id
        if description is not _UNSET:
            verify_settings["description"] = description[:1024] if isinstance(description, str) else description
        if button_label is not _UNSET:
            verify_settings["button_label"] = button_label[:80] if isinstance(button_label, str) else button_label

        settings["verify_settings"] = verify_settings
        guild["settings"] = settings
        self.save()

    def update_log_settings(
        self,
        guild_id: int,
        *,
        category_id: object = _UNSET,
        verify_log_channel_id: object = _UNSET,
        ticket_log_channel_id: object = _UNSET,
        member_log_channel_id: object = _UNSET,
    ) -> None:
        guild = self._guild_bucket(guild_id)
        settings = guild.setdefault("settings", {})
        log_settings = settings.setdefault("log_settings", default_log_settings())

        if category_id is not _UNSET:
            log_settings["category_id"] = category_id
        if verify_log_channel_id is not _UNSET:
            log_settings["verify_log_channel_id"] = verify_log_channel_id
        if ticket_log_channel_id is not _UNSET:
            log_settings["ticket_log_channel_id"] = ticket_log_channel_id
        if member_log_channel_id is not _UNSET:
            log_settings["member_log_channel_id"] = member_log_channel_id

        settings["log_settings"] = log_settings
        guild["settings"] = settings
        self.save()

    def update_invite_settings(
        self,
        guild_id: int,
        *,
        enabled: object = _UNSET,
        channel_id: object = _UNSET,
    ) -> None:
        guild = self._guild_bucket(guild_id)
        settings = guild.setdefault("settings", {})
        invite_settings = settings.setdefault("invite_settings", default_invite_settings())

        if enabled is not _UNSET:
            invite_settings["enabled"] = bool(enabled)
        if channel_id is not _UNSET:
            invite_settings["channel_id"] = channel_id

        settings["invite_settings"] = invite_settings
        guild["settings"] = settings
        self.save()

    def _invite_tracking_bucket(self, guild_id: int) -> Dict[str, Dict[str, object]]:
        guild = self._guild_bucket(guild_id)
        invite_tracking = guild.setdefault("invite_tracking", {"member_invites": {}, "member_inviter": {}})
        invite_tracking.setdefault("member_invites", {})
        invite_tracking.setdefault("member_inviter", {})
        return invite_tracking

    def record_invite_join(self, guild_id: int, inviter_id: int, joined_member_id: int) -> None:
        bucket = self._invite_tracking_bucket(guild_id)
        member_invites = bucket.setdefault("member_invites", {})
        inviter_stats = member_invites.setdefault(str(inviter_id), {"joins": 0, "leaves": 0})
        inviter_stats["joins"] = int(inviter_stats.get("joins", 0)) + 1
        member_invites[str(inviter_id)] = inviter_stats

        member_inviter = bucket.setdefault("member_inviter", {})
        member_inviter[str(joined_member_id)] = inviter_id
        self.save()

    def record_invite_leave(self, guild_id: int, left_member_id: int) -> Optional[int]:
        bucket = self._invite_tracking_bucket(guild_id)
        member_inviter = bucket.setdefault("member_inviter", {})
        inviter_id_raw = member_inviter.pop(str(left_member_id), None)
        inviter_id = parse_int_id(inviter_id_raw)
        if not inviter_id:
            self.save()
            return None

        member_invites = bucket.setdefault("member_invites", {})
        inviter_stats = member_invites.setdefault(str(inviter_id), {"joins": 0, "leaves": 0})
        inviter_stats["leaves"] = int(inviter_stats.get("leaves", 0)) + 1
        member_invites[str(inviter_id)] = inviter_stats
        self.save()
        return inviter_id

    def invite_stats_for_member(self, guild_id: int, member_id: int) -> Dict[str, int]:
        bucket = self._invite_tracking_bucket(guild_id)
        member_invites = bucket.setdefault("member_invites", {})
        stats = member_invites.get(str(member_id), {})
        joins = int(stats.get("joins", 0))
        leaves = int(stats.get("leaves", 0))
        return {
            "joins": joins,
            "leaves": leaves,
            "invites": joins - leaves,
        }

    def inviter_for_member(self, guild_id: int, member_id: int) -> Optional[int]:
        bucket = self._invite_tracking_bucket(guild_id)
        inviter_raw = bucket.setdefault("member_inviter", {}).get(str(member_id))
        return parse_int_id(inviter_raw)

    def update_settings(
        self,
        guild_id: int,
        *,
        shop_name: Optional[str] = None,
        currency_symbol: Optional[str] = None,
        cart_public: Optional[bool] = None,
    ) -> None:
        guild = self._guild_bucket(guild_id)
        settings = guild.setdefault("settings", {})

        if shop_name is not None:
            settings["shop_name"] = shop_name
        if currency_symbol is not None:
            settings["currency_symbol"] = currency_symbol
        if cart_public is not None:
            settings["cart_public"] = cart_public

        guild["settings"] = settings
        self.save()

    def list_materials(self, guild_id: int) -> List[Material]:
        guild = self._guild_bucket(guild_id)
        mats = guild.get("materials", [])
        return [Material(**m) for m in mats]

    def get_material(self, guild_id: int, material_name: str) -> Optional[Material]:
        target = material_name.strip().lower()
        for material in self.list_materials(guild_id):
            if material.name.lower() == target:
                return material
        return None

    def add_or_update_material(self, guild_id: int, material: Material) -> Tuple[bool, Material]:
        guild = self._guild_bucket(guild_id)
        mats = guild.get("materials", [])

        for i, existing in enumerate(mats):
            if existing["name"].lower() == material.name.lower():
                mats[i] = {
                    "name": material.name,
                    "price": material.price,
                    "emoji": material.emoji,
                }
                guild["materials"] = mats
                self.save()
                return True, material

        mats.append({
            "name": material.name,
            "price": material.price,
            "emoji": material.emoji,
        })
        mats.sort(key=lambda m: m["name"].lower())
        guild["materials"] = mats
        self.save()
        return False, material

    def remove_material(self, guild_id: int, material_name: str) -> bool:
        guild = self._guild_bucket(guild_id)
        mats = guild.get("materials", [])
        target = material_name.strip().lower()

        original_len = len(mats)
        mats = [m for m in mats if m["name"].lower() != target]
        removed = len(mats) != original_len
        guild["materials"] = mats

        if removed:
            for uid, cart in guild.get("carts", {}).items():
                if target in cart:
                    del cart[target]
                guild["carts"][uid] = cart
            self.save()

        return removed

    def add_to_cart(self, guild_id: int, user_id: int, material_name: str, quantity: int) -> bool:
        material = self.get_material(guild_id, material_name)
        if not material:
            return False

        guild = self._guild_bucket(guild_id)
        carts = guild.setdefault("carts", {})
        uid = str(user_id)
        cart = carts.setdefault(uid, {})

        key = material.name.lower()
        cart[key] = cart.get(key, 0) + quantity

        carts[uid] = cart
        guild["carts"] = carts
        self.save()
        return True

    def remove_from_cart(self, guild_id: int, user_id: int, material_name: str, quantity: Optional[int]) -> bool:
        guild = self._guild_bucket(guild_id)
        carts = guild.setdefault("carts", {})
        uid = str(user_id)
        cart = carts.get(uid, {})

        target_material = self.get_material(guild_id, material_name)
        if target_material:
            key = target_material.name.lower()
        else:
            key = material_name.strip().lower()

        if key not in cart:
            return False

        if quantity is None or quantity >= cart[key]:
            del cart[key]
        else:
            cart[key] -= quantity

        carts[uid] = cart
        guild["carts"] = carts
        self.save()
        return True

    def clear_cart(self, guild_id: int, user_id: int) -> None:
        guild = self._guild_bucket(guild_id)
        carts = guild.setdefault("carts", {})
        carts[str(user_id)] = {}
        guild["carts"] = carts
        self.save()

    def get_cart(self, guild_id: int, user_id: int) -> Dict[str, int]:
        guild = self._guild_bucket(guild_id)
        return guild.get("carts", {}).get(str(user_id), {})

    def get_giveaways(self, guild_id: int) -> Dict[str, Dict[str, object]]:
        guild = self._guild_bucket(guild_id)
        giveaways = guild.get("giveaways")
        if not isinstance(giveaways, dict):
            giveaways = {}
            guild["giveaways"] = giveaways
            self.save()
        return giveaways

    def get_giveaway(self, guild_id: int, message_id: int) -> Optional[Dict[str, object]]:
        giveaways = self.get_giveaways(guild_id)
        giveaway = giveaways.get(str(message_id))
        return giveaway if isinstance(giveaway, dict) else None

    def upsert_giveaway(self, guild_id: int, message_id: int, giveaway: Dict[str, object]) -> None:
        guild = self._guild_bucket(guild_id)
        giveaways = guild.setdefault("giveaways", {})
        giveaways[str(message_id)] = giveaway
        guild["giveaways"] = giveaways
        self.save()

    def remove_giveaway(self, guild_id: int, message_id: int) -> None:
        guild = self._guild_bucket(guild_id)
        giveaways = guild.setdefault("giveaways", {})
        giveaways.pop(str(message_id), None)
        guild["giveaways"] = giveaways
        self.save()

    # ── Drop storage ────────────────────────────────────────────────────────

    def get_drops(self, guild_id: int) -> Dict[str, Dict[str, object]]:
        guild = self._guild_bucket(guild_id)
        drops = guild.get("drops")
        if not isinstance(drops, dict):
            drops = {}
            guild["drops"] = drops
            self.save()
        return drops

    def get_drop(self, guild_id: int, message_id: int) -> Optional[Dict[str, object]]:
        drops = self.get_drops(guild_id)
        drop = drops.get(str(message_id))
        return drop if isinstance(drop, dict) else None

    def upsert_drop(self, guild_id: int, message_id: int, drop: Dict[str, object]) -> None:
        guild = self._guild_bucket(guild_id)
        drops = guild.setdefault("drops", {})
        drops[str(message_id)] = drop
        guild["drops"] = drops
        self.save()

    def remove_drop(self, guild_id: int, message_id: int) -> None:
        guild = self._guild_bucket(guild_id)
        drops = guild.setdefault("drops", {})
        drops.pop(str(message_id), None)
        guild["drops"] = drops
        self.save()

    def reset_guild_data(self, guild_id: int) -> None:
        gid = str(guild_id)
        guilds = self.data.setdefault("guilds", {})
        if gid in guilds:
            del guilds[gid]
        self._guild_bucket(guild_id)
        self.save()


def money(value: float, currency_symbol: str = DEFAULT_CURRENCY_SYMBOL) -> str:
    return f"{currency_symbol}{value:,.2f}"


def guild_shop_name(storage: ShopStorage, guild_id: int) -> str:
    settings = storage.get_settings(guild_id)
    return str(settings.get("shop_name") or DEFAULT_SHOP_NAME)


def guild_currency_symbol(storage: ShopStorage, guild_id: int) -> str:
    settings = storage.get_settings(guild_id)
    symbol = str(settings.get("currency_symbol") or DEFAULT_CURRENCY_SYMBOL)
    return symbol[:3]


def guild_cart_public(storage: ShopStorage, guild_id: int) -> bool:
    settings = storage.get_settings(guild_id)
    return bool(settings.get("cart_public", True))


def parse_int_id(value: object) -> Optional[int]:
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def normalize_ticket_key(raw: str) -> str:
    key = raw.strip().lower()
    key = re.sub(r"[^a-z0-9_-]+", "-", key)
    while "--" in key:
        key = key.replace("--", "-")
    return key.strip("-")[:50]


def ordinal(value: int) -> str:
    if 10 <= value % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(value % 10, "th")
    return f"{value}{suffix}"


def is_ticket_channel(channel: discord.TextChannel) -> bool:
    topic = channel.topic or ""
    return "ticket_owner:" in topic and "ticket_status:" in topic


def ticket_owner_id_from_topic(topic: str) -> Optional[int]:
    marker = "ticket_owner:"
    for part in topic.split("|"):
        part = part.strip()
        if part.startswith(marker):
            raw = part[len(marker):]
            if raw.isdigit():
                return int(raw)
    return None


def find_open_ticket_channel(guild: discord.Guild, owner_id: int) -> Optional[discord.TextChannel]:
    for channel in guild.text_channels:
        topic = channel.topic or ""
        if f"ticket_owner:{owner_id}" in topic and "ticket_status:open" in topic:
            return channel
    return None


def safe_channel_name(name: str) -> str:
    filtered = "".join(ch.lower() if (ch.isalnum() or ch in "-_") else "-" for ch in name.strip())
    while "--" in filtered:
        filtered = filtered.replace("--", "-")
    return filtered.strip("-")[:70] or "user"


def parse_duration_to_seconds(raw: str) -> Optional[int]:
    value = raw.strip().lower().replace(" ", "")
    if not value:
        return None

    pattern = re.compile(r"(\d+)([smhd])")
    total = 0
    consumed = ""
    unit_map = {"s": 1, "m": 60, "h": 3600, "d": 86400}

    for amount_str, unit in pattern.findall(value):
        amount = int(amount_str)
        total += amount * unit_map[unit]
        consumed += f"{amount_str}{unit}"

    if consumed != value or total <= 0:
        return None
    return total


def dt_from_unix(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, tz=timezone.utc)


def now_unix() -> int:
    return int(datetime.now(tz=timezone.utc).timestamp())


def ticket_panel_embed(storage: ShopStorage, guild_id: int) -> discord.Embed:
    settings = storage.get_ticket_settings(guild_id)
    image_url = str(settings.get("image_url") or DEFAULT_TICKET_IMAGE_URL)
    title = str(settings.get("panel_title") or DEFAULT_PANEL_TITLE)
    description = str(settings.get("panel_description") or DEFAULT_PANEL_DESCRIPTION)
    footer = str(settings.get("panel_footer") or DEFAULT_PANEL_FOOTER)

    embed = discord.Embed(
        title=title,
        description=description,
        color=discord.Color.blurple(),
    )
    embed.set_thumbnail(url=image_url)
    embed.set_footer(text=footer)
    return embed


def welcome_embed(storage: ShopStorage, guild: discord.Guild, member: discord.Member) -> discord.Embed:
    ws = storage.get_welcome_settings(guild.id)
    welcome_name = str(ws.get("name") or DEFAULT_WELCOME_NAME)
    member_count = guild.member_count or len(guild.members)
    member_position = ordinal(member_count)

    embed = discord.Embed(
        title=f"Welcome to {welcome_name}",
        description=f"You are the {member_position} member",
        color=discord.Color.dark_embed(),
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    return embed


def verify_panel_embed(storage: ShopStorage, guild: discord.Guild) -> discord.Embed:
    vs = storage.get_verify_settings(guild.id)
    verify_name = str(vs.get("name") or DEFAULT_SHOP_NAME)
    description = str(vs.get("description") or DEFAULT_VERIFY_DESCRIPTION)

    embed = discord.Embed(
        title=f"{verify_name} | Verification",
        description=description,
        color=discord.Color.gold(),
    )
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    return embed


async def send_log_embed(storage: ShopStorage, guild: discord.Guild, log_key: str, embed: discord.Embed) -> None:
    ls = storage.get_log_settings(guild.id)
    key_map = {
        "verify": "verify_log_channel_id",
        "ticket": "ticket_log_channel_id",
        "member": "member_log_channel_id",
    }
    channel_id = parse_int_id(ls.get(key_map.get(log_key, "")))
    if not channel_id:
        return

    channel = guild.get_channel(channel_id)
    if not isinstance(channel, discord.TextChannel):
        return

    try:
        await channel.send(embed=embed)
    except discord.Forbidden:
        return


def verify_log_embed(member: discord.Member, role: discord.Role) -> discord.Embed:
    embed = discord.Embed(
        title="✅ Verification Success",
        description=(
            f"Member: {member.mention}\n"
            f"Role: {role.mention}\n"
            f"User ID: {member.id}"
        ),
        color=discord.Color.green(),
    )
    embed.set_footer(text="Verify Logs")
    return embed


def ticket_log_embed(*, action: str, guild: discord.Guild, channel: discord.TextChannel, actor: discord.Member | discord.User, owner_id: Optional[int]) -> discord.Embed:
    owner_mention = f"<@{owner_id}>" if owner_id else "Unknown"
    embed = discord.Embed(
        title=f"🎫 Ticket {action}",
        description=(
            f"Channel: {channel.name}\n"
            f"Owner: {owner_mention}\n"
            f"Action by: {actor.mention}"
        ),
        color=discord.Color.blurple(),
    )
    embed.add_field(name="Channel ID", value=str(channel.id), inline=True)
    embed.add_field(name="Guild", value=guild.name, inline=True)
    embed.set_footer(text="Ticket Logs")
    return embed


def member_log_embed(member: discord.Member, *, action: str) -> discord.Embed:
    title = "📥 Member Joined" if action == "join" else "📤 Member Left"
    color = discord.Color.green() if action == "join" else discord.Color.orange()
    embed = discord.Embed(
        title=title,
        description=(
            f"Member: {member.mention}\n"
            f"User ID: {member.id}\n"
            f"Account: {member.name}"
        ),
        color=color,
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.set_footer(text="Member Logs")
    return embed


INVITE_CACHE: Dict[int, Dict[str, Tuple[int, Optional[int]]]] = {}


async def refresh_invite_cache_for_guild(guild: discord.Guild) -> None:
    try:
        invites = await guild.invites()
    except (discord.Forbidden, discord.HTTPException):
        INVITE_CACHE[guild.id] = {}
        return

    cache: Dict[str, Tuple[int, Optional[int]]] = {}
    for invite in invites:
        inviter_id = invite.inviter.id if invite.inviter else None
        cache[invite.code] = (invite.uses or 0, inviter_id)
    INVITE_CACHE[guild.id] = cache


async def resolve_inviter_for_join(guild: discord.Guild) -> Tuple[Optional[int], Optional[str]]:
    previous = INVITE_CACHE.get(guild.id, {})
    try:
        invites = await guild.invites()
    except (discord.Forbidden, discord.HTTPException):
        return None, None

    current: Dict[str, Tuple[int, Optional[int]]] = {}
    inviter_id: Optional[int] = None
    used_code: Optional[str] = None

    for invite in invites:
        uses = invite.uses or 0
        inv_id = invite.inviter.id if invite.inviter else None
        current[invite.code] = (uses, inv_id)

        prev_uses = previous.get(invite.code, (0, None))[0]
        if uses > prev_uses and inviter_id is None:
            inviter_id = inv_id
            used_code = invite.code

    INVITE_CACHE[guild.id] = current
    return inviter_id, used_code


def invite_track_embed(*, member: discord.Member, inviter_id: Optional[int], invite_code: Optional[str], stats: Dict[str, int], action: str) -> discord.Embed:
    if action == "join":
        title = "📨 הזמנה חדשה"
        color = discord.Color.green()
        desc_action = "הצטרף דרך הזמנה"
    else:
        title = "📤 עזיבה של מוזמן"
        color = discord.Color.orange()
        desc_action = "עזב את השרת"

    inviter_text = f"<@{inviter_id}>" if inviter_id else "לא זוהה"
    code_text = invite_code or "לא זוהה"

    embed = discord.Embed(
        title=title,
        description=(
            f"משתמש: {member.mention}\n"
            f"פעולה: {desc_action}\n"
            f"מזמין: {inviter_text}"
        ),
        color=color,
    )
    embed.add_field(name="קוד הזמנה", value=code_text, inline=True)
    embed.add_field(name="סה\"כ הזמנות", value=str(stats.get("invites", 0)), inline=True)
    embed.add_field(name="כניסות", value=str(stats.get("joins", 0)), inline=True)
    embed.add_field(name="יציאות", value=str(stats.get("leaves", 0)), inline=True)
    embed.set_footer(text=f"User ID: {member.id}")
    return embed


async def send_invite_track_embed(storage: ShopStorage, guild: discord.Guild, embed: discord.Embed) -> None:
    invite_settings = storage.get_invite_settings(guild.id)
    if not bool(invite_settings.get("enabled", True)):
        return

    channel_id = parse_int_id(invite_settings.get("channel_id"))
    if not channel_id:
        return

    channel = guild.get_channel(channel_id)
    if not isinstance(channel, discord.TextChannel):
        return

    try:
        await channel.send(embed=embed)
    except (discord.Forbidden, discord.HTTPException):
        return


def giveaway_embed(guild: discord.Guild, giveaway: Dict[str, object], *, ended: bool = False, winner_mentions: str = "") -> discord.Embed:
    prize = str(giveaway.get("prize") or "הגרלה")
    host_id = parse_int_id(giveaway.get("host_id"))
    winner_count = int(giveaway.get("winner_count") or 1)
    participants = giveaway.get("participants")
    participant_count = len(participants) if isinstance(participants, list) else 0
    ends_at = int(giveaway.get("ends_at") or now_unix())
    shop_name = guild_shop_name(storage, guild.id)

    if ended:
        description = f"ההגרלה הסתיימה. הנה התוצאות הסופיות:\n\n{winner_mentions or 'לא היו משתתפים תקינים.'}"
        title = f"🏁 {shop_name} | תוצאות הגרלה"
        color = discord.Color.orange()
    else:
        description = (
            "לחצו על הכפתור למטה כדי להשתתף. "
            "בסיום הזמן המערכת תבחר זוכים אוטומטית."
        )
        title = f"🎉 {shop_name} | הגרלה פעילה"
        color = discord.Color.magenta()

    embed = discord.Embed(title=title, description=description, color=color)
    embed.add_field(name="🎁 פרס", value=f"**{prize}**", inline=False)
    embed.add_field(name="👑 נפתח על ידי", value=f"<@{host_id}>", inline=True)
    embed.add_field(name="🏆 כמות זוכים", value=str(winner_count), inline=True)
    embed.add_field(name="👥 משתתפים", value=str(participant_count), inline=True)
    if not ended:
        embed.add_field(name="⏰ מסתיים", value=f"<t:{ends_at}:F>\n(<t:{ends_at}:R>)", inline=False)
        embed.set_footer(text="בהצלחה לכל המשתתפים")
    else:
        embed.set_footer(text="הגרלה הסתיימה")
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    return embed


async def conclude_giveaway(storage: ShopStorage, guild: discord.Guild, message_id: int, *, ended_by: Optional[discord.abc.User] = None) -> bool:
    giveaway = storage.get_giveaway(guild.id, message_id)
    if not giveaway or bool(giveaway.get("ended", False)):
        return False

    participants_raw = giveaway.get("participants")
    participants = [int(uid) for uid in participants_raw] if isinstance(participants_raw, list) else []
    winner_count = max(1, int(giveaway.get("winner_count") or 1))

    if participants:
        winners = random.sample(participants, k=min(winner_count, len(participants)))
        winner_mentions = "🏆 הזוכים: " + " ".join(f"<@{uid}>" for uid in winners)
    else:
        winners = []
        winner_mentions = "לא היו משתתפים בהגרלה הזאת."

    giveaway["ended"] = True
    giveaway["ended_at"] = now_unix()
    giveaway["winner_ids"] = winners
    storage.upsert_giveaway(guild.id, message_id, giveaway)

    channel_id = parse_int_id(giveaway.get("channel_id"))
    channel = guild.get_channel(channel_id) if channel_id else None
    if not isinstance(channel, discord.TextChannel):
        return True

    message: Optional[discord.Message] = None
    try:
        message = await channel.fetch_message(message_id)
    except (discord.NotFound, discord.Forbidden, discord.HTTPException):
        message = None

    ended_embed = giveaway_embed(guild, giveaway, ended=True, winner_mentions=winner_mentions)
    if message is not None:
        try:
            await message.edit(embed=ended_embed, view=None)
        except (discord.Forbidden, discord.HTTPException):
            pass

    end_note = f"\nנסגר על ידי: {ended_by.mention}" if ended_by else ""
    try:
        await channel.send(f"🎉 ההגרלה הסתיימה! {winner_mentions}{end_note}")
    except (discord.Forbidden, discord.HTTPException):
        pass

    return True


class GiveawayJoinView(discord.ui.View):
    def __init__(self, storage: ShopStorage):
        super().__init__(timeout=None)
        self.storage = storage

    @discord.ui.button(label=DEFAULT_GIVEAWAY_BUTTON_LABEL, style=discord.ButtonStyle.success, custom_id="giveaway:join")
    async def join_giveaway(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        member = interaction.user
        message = interaction.message
        if not guild or not isinstance(member, discord.Member) or message is None:
            await interaction.response.send_message("הכפתור עובד רק מתוך הודעת הגרלה בשרת.", ephemeral=True)
            return

        giveaway = self.storage.get_giveaway(guild.id, message.id)
        if not giveaway:
            await interaction.response.send_message("ההגרלה הזאת כבר לא פעילה.", ephemeral=True)
            return

        if bool(giveaway.get("ended", False)) or int(giveaway.get("ends_at") or 0) <= now_unix():
            await interaction.response.send_message("ההגרלה כבר הסתיימה.", ephemeral=True)
            return

        participants_raw = giveaway.get("participants")
        participants = [int(uid) for uid in participants_raw] if isinstance(participants_raw, list) else []
        if member.id in participants:
            await interaction.response.send_message("כבר נרשמת להגרלה הזאת.", ephemeral=True)
            return

        participants.append(member.id)
        giveaway["participants"] = participants
        self.storage.upsert_giveaway(guild.id, message.id, giveaway)

        try:
            await message.edit(embed=giveaway_embed(guild, giveaway), view=self)
        except (discord.Forbidden, discord.HTTPException):
            pass

        await interaction.response.send_message("✅ נרשמת להגרלה בהצלחה. בהצלחה!", ephemeral=True)


# ─────────────────────────────────────────────────────────────────────────────
# Drop system
# ─────────────────────────────────────────────────────────────────────────────

def drop_embed(
    guild: discord.Guild,
    drop: Dict[str, object],
    *,
    claimed: bool = False,
) -> discord.Embed:
    prize = str(drop.get("prize") or "לא צוין")
    winner_id = drop.get("winner_id")
    required_role_id = parse_int_id(drop.get("required_role_id"))
    shop_name = guild_shop_name(storage, guild.id)

    if claimed and winner_id:
        color = discord.Color.from_rgb(34, 197, 94)   # green — claimed
        status_icon = "✅"
        winner_value = f"<@{winner_id}>"
        button_notice = ""
    else:
        color = discord.Color.from_rgb(249, 115, 22)  # orange — live
        status_icon = "🎁"
        winner_value = "אין עוד מנצח!"
        button_notice = ""

    embed = discord.Embed(
        title=f"🧱 {shop_name} — Drop חדש! 🧱",
        color=color,
    )

    embed.add_field(name="🎁 פרס ה-Drop", value=f"**{prize}**", inline=False)
    embed.add_field(name="🏆 זוכה", value=winner_value, inline=True)

    if required_role_id:
        role = guild.get_role(required_role_id)
        role_mention = role.mention if role else f"<@&{required_role_id}>"
        embed.add_field(name="🎭 רול נדרש", value=role_mention, inline=True)

    if claimed:
        embed.description = f"{status_icon} הפרס נתפס! מזל טוב לזוכה!"
    else:
        embed.description = (
            f"⚡ **הראשון עם הרול המתאים שלוחץ — זוכה!**\n"
            f"לחץ על הכפתור למטה כדי לתפוס את הפרס לפני כולם!"
        )

    embed.set_footer(text=f"{shop_name} • Drop System")
    return embed


class DropClaimView(discord.ui.View):
    def __init__(self, storage: ShopStorage):
        super().__init__(timeout=None)
        self.storage = storage

    @discord.ui.button(label="🎁 תפוס את הפרס!", style=discord.ButtonStyle.success, custom_id="drop:claim")
    async def claim_drop(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        member = interaction.user
        message = interaction.message
        if not guild or not isinstance(member, discord.Member) or message is None:
            await interaction.response.send_message("הכפתור עובד רק מתוך הודעת Drop בשרת.", ephemeral=True)
            return

        drop = self.storage.get_drop(guild.id, message.id)
        if not drop:
            await interaction.response.send_message("ה-Drop הזה כבר לא פעיל.", ephemeral=True)
            return

        if bool(drop.get("claimed", False)):
            await interaction.response.send_message("😔 אוחה! הפרס כבר נתפס.", ephemeral=True)
            return

        # Check required role
        required_role_id = parse_int_id(drop.get("required_role_id"))
        if required_role_id:
            has_role = any(r.id == required_role_id for r in member.roles)
            if not has_role:
                role = guild.get_role(required_role_id)
                role_name = role.name if role else str(required_role_id)
                await interaction.response.send_message(
                    f"❌ אין לך את הרול הנדרש: **{role_name}**",
                    ephemeral=True,
                )
                return

        # Claim the drop — disable button immediately to prevent race conditions
        drop["claimed"] = True
        drop["winner_id"] = member.id
        self.storage.upsert_drop(guild.id, message.id, drop)

        button.disabled = True
        button.label = "הפרס כבר נלקח"
        button.style = discord.ButtonStyle.secondary

        try:
            await message.edit(embed=drop_embed(guild, drop, claimed=True), view=self)
        except (discord.Forbidden, discord.HTTPException):
            pass

        await interaction.response.send_message(
            f"🎉 **מזל טוב {member.mention}!** זכית בפרס: **{drop.get('prize')}**",
            ephemeral=False,
        )


class TicketCloseView(discord.ui.View):
    def __init__(self, storage: ShopStorage):
        super().__init__(timeout=None)
        self.storage = storage

    @discord.ui.button(label="🔒 סגור טיקט", style=discord.ButtonStyle.danger, custom_id="ticket_channel:close")
    async def close_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        channel = interaction.channel
        if not guild or not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message("הכפתור זמין רק בתוך ערוץ טיקט.", ephemeral=True)
            return

        if not is_ticket_channel(channel):
            await interaction.response.send_message("הערוץ הזה אינו מזוהה כטיקט פעיל של המערכת.", ephemeral=True)
            return

        topic = channel.topic or ""
        owner_id = ticket_owner_id_from_topic(topic)
        actor = interaction.user
        actor_is_admin = isinstance(actor, discord.Member) and actor.guild_permissions.administrator

        ticket_settings = self.storage.get_ticket_settings(guild.id)
        staff_role_id = parse_int_id(ticket_settings.get("staff_role_id"))
        actor_is_staff = False
        if isinstance(actor, discord.Member) and staff_role_id:
            actor_is_staff = any(role.id == staff_role_id for role in actor.roles)

        if owner_id is None:
            await interaction.response.send_message("לא זוהה בעל הטיקט בערוץ הזה.", ephemeral=True)
            return

        if actor.id != owner_id and not actor_is_admin and not actor_is_staff:
            await interaction.response.send_message("רק פותח הטיקט או צוות יכולים לסגור.", ephemeral=True)
            return

        owner = guild.get_member(owner_id)
        if owner:
            overwrite = channel.overwrites_for(owner)
            overwrite.send_messages = False
            await channel.set_permissions(owner, overwrite=overwrite)

        new_topic = topic.replace("ticket_status:open", "ticket_status:closed")
        if new_topic == topic and "ticket_status:closed" not in new_topic:
            new_topic = f"{topic} | ticket_status:closed".strip(" |")

        new_name = channel.name
        if not new_name.startswith("closed-"):
            new_name = f"closed-{new_name}"[:95]

        await channel.edit(name=new_name, topic=new_topic)
        await send_log_embed(
            self.storage,
            guild,
            "ticket",
            ticket_log_embed(
                action="Closed",
                guild=guild,
                channel=channel,
                actor=actor,
                owner_id=owner_id,
            ),
        )
        await interaction.response.send_message(
            embed=discord.Embed(
                title="הטיקט נסגר",
                description="הערוץ ננעל עבור פותח הטיקט. צוות עדיין יכול לצפות בו.",
                color=discord.Color.orange(),
            ),
            ephemeral=True,
        )

    @discord.ui.button(label="🗑️ מחק טיקט", style=discord.ButtonStyle.secondary, custom_id="ticket_channel:delete")
    async def delete_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        channel = interaction.channel
        if not guild or not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message("הכפתור זמין רק בתוך ערוץ טיקט.", ephemeral=True)
            return

        if not is_ticket_channel(channel):
            await interaction.response.send_message("הערוץ הזה אינו מזוהה כטיקט של המערכת.", ephemeral=True)
            return

        actor = interaction.user
        ticket_settings = self.storage.get_ticket_settings(guild.id)
        staff_role_id = parse_int_id(ticket_settings.get("staff_role_id"))

        actor_is_admin = isinstance(actor, discord.Member) and actor.guild_permissions.administrator
        actor_is_staff = isinstance(actor, discord.Member) and bool(
            staff_role_id and any(role.id == staff_role_id for role in actor.roles)
        )

        if not actor_is_admin and not actor_is_staff:
            await interaction.response.send_message("רק אדמין או צוות טיקטים יכולים למחוק טיקט.", ephemeral=True)
            return

        owner_id = ticket_owner_id_from_topic(channel.topic or "")
        await send_log_embed(
            self.storage,
            guild,
            "ticket",
            ticket_log_embed(
                action="Deleted",
                guild=guild,
                channel=channel,
                actor=actor,
                owner_id=owner_id,
            ),
        )

        await interaction.response.send_message("הטיקט יימחק בעוד 3 שניות...", ephemeral=True)
        await channel.delete(reason=f"Ticket deleted by {actor} ({actor.id})")


class TicketCategorySelect(discord.ui.Select):
    def __init__(self, storage: ShopStorage, categories: Optional[List[Dict[str, str]]] = None):
        self.storage = storage
        source_categories = categories or default_ticket_categories()
        options = [
            discord.SelectOption(
                label=item["label"][:100],
                value=item["key"][:100],
                emoji=item.get("emoji") or None,
            )
            for item in source_categories[:25]
        ]
        super().__init__(
            placeholder="בחר קטגוריה לפתיחת פנייה...",
            min_values=1,
            max_values=1,
            options=options,
            custom_id="ticket_panel:category_select",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        member = interaction.user

        if not guild or not isinstance(member, discord.Member):
            await interaction.response.send_message("פתיחת טיקט זמינה רק מתוך שרת.", ephemeral=True)
            return

        existing = find_open_ticket_channel(guild, member.id)
        if existing:
            await interaction.response.send_message(
                embed=discord.Embed(
                    title="כבר יש לך טיקט פתוח",
                    description=f"יש לך טיקט פעיל: {existing.mention}",
                    color=discord.Color.orange(),
                ),
                ephemeral=True,
            )
            return

        categories = self.storage.get_ticket_categories(guild.id)
        selected_key = self.values[0]
        selected = next((item for item in categories if item.get("key") == selected_key), None)
        if not selected:
            await interaction.response.send_message("הקטגוריה שנבחרה אינה זמינה כרגע.", ephemeral=True)
            return

        settings = self.storage.get_ticket_settings(guild.id)
        staff_role_id = parse_int_id(settings.get("staff_role_id"))
        category_id = parse_int_id(settings.get("category_id"))

        category_channel = guild.get_channel(category_id) if category_id else None
        if category_channel and not isinstance(category_channel, discord.CategoryChannel):
            category_channel = None

        overwrites: Dict[discord.abc.Snowflake, discord.PermissionOverwrite] = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            member: discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                attach_files=True,
                embed_links=True,
            ),
            guild.me: discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                manage_channels=True,
                manage_messages=True,
            ),
        }

        if staff_role_id:
            staff_role = guild.get_role(staff_role_id)
            if staff_role:
                overwrites[staff_role] = discord.PermissionOverwrite(
                    view_channel=True,
                    send_messages=True,
                    read_message_history=True,
                    manage_messages=True,
                )

        ticket_name = f"ticket-{safe_channel_name(member.display_name)}"
        topic = (
            f"ticket_owner:{member.id} | "
            f"ticket_category:{selected.get('key', 'general')} | "
            "ticket_status:open"
        )

        channel = await guild.create_text_channel(
            name=ticket_name,
            category=category_channel,
            overwrites=overwrites,
            topic=topic,
            reason=f"Ticket created by {member} ({member.id})",
        )

        opening_embed = discord.Embed(
            title="הטיקט נפתח בהצלחה",
            description=(
                f"שלום {member.mention}, תודה שפנית אלינו.\n"
                f"קטגוריה: **{selected.get('emoji', '')} {selected.get('label', 'כללי')}**\n"
                "נציג יענה לך בהקדם."
            ),
            color=discord.Color.green(),
        )
        opening_embed.set_footer(text=f"User ID: {member.id}")
        await channel.send(content=member.mention, embed=opening_embed, view=TicketCloseView(self.storage))
        await send_log_embed(
            self.storage,
            guild,
            "ticket",
            ticket_log_embed(
                action="Opened",
                guild=guild,
                channel=channel,
                actor=member,
                owner_id=member.id,
            ),
        )

        await interaction.response.send_message(
            embed=discord.Embed(
                title="✅ הטיקט נוצר",
                description=f"הטיקט שלך נפתח כאן: {channel.mention}",
                color=discord.Color.green(),
            ),
            ephemeral=True,
        )


class TicketPanelView(discord.ui.View):
    def __init__(self, storage: ShopStorage, guild_id: Optional[int] = None):
        super().__init__(timeout=None)
        categories = storage.get_ticket_categories(guild_id) if guild_id is not None else default_ticket_categories()
        self.add_item(TicketCategorySelect(storage, categories))


def build_materials_embed(storage: ShopStorage, guild: discord.Guild, materials: List[Material]) -> discord.Embed:
    currency_symbol = guild_currency_symbol(storage, guild.id)
    embed = discord.Embed(
        title=f"🛍️ {guild_shop_name(storage, guild.id)}",
        description="אפשר לעיין בחומרים הזמינים כאן.",
        color=discord.Color.blue(),
    )
    embed.set_footer(text="להוספה לעגלה: /cart_add")

    if not materials:
        embed.add_field(name="אין עדיין חומרים", value="מנהלים יכולים להוסיף חומרים דרך /admin_menu.", inline=False)
        return embed

    for material in materials:
        embed.add_field(
            name=material.display_name(),
            value=f"מחיר: **{money(material.price, currency_symbol)}**",
            inline=True,
        )
    return embed


def build_cart_embed(storage: ShopStorage, guild: discord.Guild, user: discord.User | discord.Member) -> discord.Embed:
    cart = storage.get_cart(guild.id, user.id)
    materials = {m.name.lower(): m for m in storage.list_materials(guild.id)}
    currency_symbol = guild_currency_symbol(storage, guild.id)

    embed = discord.Embed(
        title=f"🛒 העגלה של {user.display_name}",
        description="הפריטים שנמצאים כרגע בעגלה.",
        color=discord.Color.green(),
    )

    if not cart:
        embed.add_field(name="🧺 העגלה ריקה", value="כדי להתחיל: /cart או /materials ואז /cart_add.", inline=False)
        embed.set_footer(text=f'סה"כ: {money(0, currency_symbol)}')
        return embed

    total = 0.0
    lines = []
    for key, qty in cart.items():
        material = materials.get(key)
        if not material:
            continue
        subtotal = material.price * qty
        total += subtotal
        lines.append(f"🛍️ {material.display_name()} x **{qty}** = **{money(subtotal, currency_symbol)}**")

    if not lines:
        embed.add_field(
            name="⚠️ פריטים לא זמינים",
            value="חלק מהפריטים בעגלה כבר לא קיימים. בקש ממנהל לעדכן את החנות.",
            inline=False,
        )
    else:
        embed.add_field(name="📦 פריטים בעגלה", value="\n".join(lines), inline=False)

    embed.set_footer(text=f'סה"כ: {money(total, currency_symbol)}')
    return embed


def build_cart_shop_embed(
    storage: ShopStorage,
    guild: discord.Guild,
    materials: List[Material],
    selected_key: Optional[str] = None,
) -> discord.Embed:
    embed = discord.Embed(
        title=f"🛒 {guild_shop_name(storage, guild.id)}",
        description="בחר חומר מהרשימה כדי לפתוח חלון כמות ולקנות.",
        color=discord.Color.blurple(),
    )

    if not materials:
        embed.add_field(name="📭 אין חומרים זמינים", value="מנהל צריך להוסיף חומרים קודם דרך /admin_menu.", inline=False)
        return embed

    if len(materials) > 25:
        embed.set_footer(text="מוצגים 25 חומרים ראשונים בלבד בתפריט הבחירה.")
    else:
        embed.set_footer(text="לאחר הקנייה תישלח עגלת הקניות המעודכנת בערוץ.")

    return embed


class CartQuantityModal(discord.ui.Modal, title="כמה לקנות?"):
    quantity_input = discord.ui.TextInput(
        label="כמות",
        placeholder="לדוגמה: 3",
        max_length=4,
    )

    def __init__(self, storage: ShopStorage, guild_id: int, user_id: int, material: Material):
        super().__init__()
        self.storage = storage
        self.guild_id = guild_id
        self.user_id = user_id
        self.material = material

    async def on_submit(self, interaction: discord.Interaction) -> None:
        raw_qty = str(self.quantity_input.value).strip()

        try:
            quantity = int(raw_qty)
            if quantity < 1:
                raise ValueError
        except ValueError:
            await interaction.response.send_message(
                embed=discord.Embed(
                    title="❌ כמות לא תקינה",
                    description="יש להכניס מספר שלם גדול מ-0.",
                    color=discord.Color.red(),
                ),
                ephemeral=False,
            )
            return

        exists = self.storage.add_to_cart(self.guild_id, self.user_id, self.material.name, quantity)
        if not exists:
            await interaction.response.send_message(
                embed=discord.Embed(
                    title="⚠️ החומר לא זמין",
                    description="החומר שנבחר כבר לא קיים בחנות.",
                    color=discord.Color.red(),
                ),
                ephemeral=False,
            )
            return

        guild = interaction.guild
        if not guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return

        subtotal = self.material.price * quantity
        currency_symbol = guild_currency_symbol(self.storage, self.guild_id)
        confirmation = discord.Embed(
            title="✅ נוסף לעגלה",
            description=f"נוסף לעגלה: **{self.material.display_name()} x {quantity}**\n💰 סכום לפריט זה: **{money(subtotal, currency_symbol)}**",
            color=discord.Color.green(),
        )
        await interaction.response.send_message(embed=confirmation, ephemeral=False)
        await interaction.followup.send(
            embed=build_cart_embed(self.storage, guild, interaction.user),
            ephemeral=False,
        )


class CartMaterialSelect(discord.ui.Select):
    def __init__(self, materials: List[Material], currency_symbol: str):
        options = [
            discord.SelectOption(
                label=material.name[:100],
                value=material.name.lower(),
                description=f"מחיר: {money(material.price, currency_symbol)}"[:100],
                emoji=material.emoji or None,
            )
            for material in materials[:25]
        ]
        super().__init__(
            placeholder="בחר חומר לקנייה",
            min_values=1,
            max_values=1,
            options=options,
            custom_id="cart_menu:material_select",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if not isinstance(view, CartMenuView):
            await interaction.response.send_message("שגיאה בתפריט הקנייה.", ephemeral=True)
            return

        view.selected_key = self.values[0]
        selected_material = None
        for material in view.materials:
            if material.name.lower() == view.selected_key:
                selected_material = material
                break

        if not selected_material:
            await interaction.response.send_message("החומר שנבחר לא נמצא יותר.", ephemeral=True)
            return

        await interaction.response.send_modal(
            CartQuantityModal(view.storage, view.guild_id, view.user_id, selected_material)
        )


class CartMenuView(discord.ui.View):
    def __init__(self, storage: ShopStorage, guild_id: int, user_id: int, materials: List[Material]):
        super().__init__(timeout=300)
        self.storage = storage
        self.guild_id = guild_id
        self.user_id = user_id
        self.materials = materials[:25]
        self.selected_key: Optional[str] = self.materials[0].name.lower() if self.materials else None
        self.cart_public = guild_cart_public(storage, guild_id)
        self.add_item(CartMaterialSelect(self.materials, guild_currency_symbol(storage, guild_id)))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("רק מי שפתח את התפריט יכול להשתמש בו.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="קנה", style=discord.ButtonStyle.success, emoji="✅", custom_id="cart_menu:buy")
    async def buy_selected(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return

        if not self.selected_key:
            await interaction.response.send_message("לא נבחר חומר לקנייה.", ephemeral=True)
            return

        selected_material = None
        for material in self.materials:
            if material.name.lower() == self.selected_key:
                selected_material = material
                break

        if not selected_material:
            await interaction.response.send_message("החומר שנבחר לא נמצא יותר.", ephemeral=True)
            return

        await interaction.response.send_modal(
            CartQuantityModal(self.storage, self.guild_id, self.user_id, selected_material)
        )

    @discord.ui.button(label="העגלה שלי", style=discord.ButtonStyle.secondary, emoji="🛒", custom_id="cart_menu:view_cart")
    async def show_cart(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        if not guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        await interaction.response.send_message(
            embed=build_cart_embed(self.storage, guild, interaction.user),
            ephemeral=not self.cart_public,
        )

    @discord.ui.button(label="אפס עגלה", style=discord.ButtonStyle.danger, emoji="🧹", custom_id="cart_menu:reset_self")
    async def reset_my_cart(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        if not guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return

        self.storage.clear_cart(guild.id, interaction.user.id)
        await interaction.response.send_message(
            embed=discord.Embed(
                title="🧹 העגלה אופסה",
                description="כל הפריטים הוסרו מהעגלה שלך.",
                color=discord.Color.orange(),
            ),
            ephemeral=not self.cart_public,
        )


class ShopNameModal(discord.ui.Modal, title="הגדרת שם חנות"):
    shop_name_input = discord.ui.TextInput(
        label="שם חנות",
        placeholder="לדוגמה: Spooky's Shop",
        max_length=60,
    )

    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__()
        self.storage = storage
        self.guild_id = guild_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        shop_name = str(self.shop_name_input.value).strip()
        if not shop_name:
            await interaction.response.send_message("שם חנות לא יכול להיות ריק.", ephemeral=True)
            return
        self.storage.update_settings(self.guild_id, shop_name=shop_name)
        await interaction.response.send_message(
            embed=discord.Embed(
                title="🏷️ שם החנות עודכן",
                description=f"השם החדש הוא: **{shop_name}**",
                color=discord.Color.green(),
            ),
            ephemeral=True,
        )


class CurrencySymbolModal(discord.ui.Modal, title="הגדרת סימן מטבע"):
    currency_input = discord.ui.TextInput(
        label="סימן מטבע",
        placeholder="לדוגמה: ₪",
        max_length=3,
    )

    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__()
        self.storage = storage
        self.guild_id = guild_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        symbol = str(self.currency_input.value).strip()
        if not symbol:
            await interaction.response.send_message("סימן מטבע לא יכול להיות ריק.", ephemeral=True)
            return
        self.storage.update_settings(self.guild_id, currency_symbol=symbol[:3])
        await interaction.response.send_message(
            embed=discord.Embed(
                title="💱 המטבע עודכן",
                description=f"הסימן החדש הוא: **{symbol[:3]}**",
                color=discord.Color.green(),
            ),
            ephemeral=True,
        )


class WelcomeNameModal(discord.ui.Modal, title="הגדרת שם ברוכים הבאים"):
    name_input = discord.ui.TextInput(
        label="שם שיופיע בהודעת ברוכים הבאים",
        placeholder="לדוגמה: Spooky's Shop",
        max_length=80,
    )

    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__()
        self.storage = storage
        self.guild_id = guild_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        name = str(self.name_input.value).strip()
        if not name:
            await interaction.response.send_message("שם מערכת הברוכים הבאים לא יכול להיות ריק.", ephemeral=True)
            return
        self.storage.update_welcome_settings(self.guild_id, name=name)
        await interaction.response.send_message(
            embed=discord.Embed(
                title="✅ שם הברוכים הבאים עודכן",
                description=f"השם החדש הוא: **{name}**",
                color=discord.Color.green(),
            ),
            ephemeral=True,
        )


class VerifyNameModal(discord.ui.Modal, title="הגדרת שם מערכת אימות"):
    name_input = discord.ui.TextInput(
        label="שם שיופיע בכותרת האימות",
        placeholder="לדוגמה: Spooky's Shop",
        max_length=80,
    )

    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__()
        self.storage = storage
        self.guild_id = guild_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        name = str(self.name_input.value).strip()
        if not name:
            await interaction.response.send_message("שם מערכת האימות לא יכול להיות ריק.", ephemeral=True)
            return
        self.storage.update_verify_settings(self.guild_id, name=name)
        await interaction.response.send_message(
            embed=discord.Embed(
                title="✅ שם האימות עודכן",
                description=f"השם החדש הוא: **{name}**",
                color=discord.Color.green(),
            ),
            ephemeral=True,
        )


class VerifyPanelTextModal(discord.ui.Modal, title="טקסט וכפתור אימות"):
    description_input = discord.ui.TextInput(
        label="תיאור הפאנל",
        style=discord.TextStyle.paragraph,
        placeholder="בכדי להשלים את האימות נא ללחוץ על הכפתור למטה",
        max_length=1024,
    )
    button_label_input = discord.ui.TextInput(
        label="טקסט הכפתור",
        placeholder="אימות",
        max_length=80,
    )

    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__()
        self.storage = storage
        self.guild_id = guild_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        description = str(self.description_input.value).strip()
        button_label = str(self.button_label_input.value).strip()

        if not description:
            await interaction.response.send_message("תיאור הפאנל לא יכול להיות ריק.", ephemeral=True)
            return
        if not button_label:
            await interaction.response.send_message("טקסט הכפתור לא יכול להיות ריק.", ephemeral=True)
            return

        self.storage.update_verify_settings(
            self.guild_id,
            description=description,
            button_label=button_label,
        )
        await interaction.response.send_message(
            embed=discord.Embed(
                title="✅ טקסט האימות עודכן",
                description="התיאור והכפתור נשמרו בהצלחה.",
                color=discord.Color.green(),
            ),
            ephemeral=True,
        )


class _VerifyRoleSelect(discord.ui.RoleSelect):
    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__(placeholder="בחר רול שיינתן באימות...", min_values=0, max_values=1)
        self.storage = storage
        self.guild_id = guild_id

    async def callback(self, interaction: discord.Interaction) -> None:
        role = self.values[0] if self.values else None
        self.storage.update_verify_settings(
            self.guild_id,
            verified_role_id=role.id if role else None,
        )
        desc = f"רול האימות הוגדר ל-{role.mention}" if role else "רול האימות נוקה."
        await interaction.response.edit_message(
            embed=discord.Embed(title="✅ רול אימות עודכן", description=desc, color=discord.Color.green()),
            view=None,
        )


class VerifyRoleView(discord.ui.View):
    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__(timeout=120)
        self.add_item(_VerifyRoleSelect(storage, guild_id))


class _VerifyPanelChannelSelect(discord.ui.ChannelSelect):
    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__(
            placeholder="בחר ערוץ לשליחת פאנל האימות...",
            channel_types=[discord.ChannelType.text],
            min_values=1,
            max_values=1,
        )
        self.storage = storage
        self.guild_id = guild_id

    async def callback(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if not guild:
            await interaction.response.send_message("שגיאה: לא מזוהה שרת.", ephemeral=True)
            return

        target = guild.get_channel(self.values[0].id)
        if not isinstance(target, discord.TextChannel):
            await interaction.response.send_message("לא נמצא ערוץ טקסט תקין.", ephemeral=True)
            return

        self.storage.update_verify_settings(self.guild_id, panel_channel_id=target.id)
        panel_msg = await target.send(embed=verify_panel_embed(self.storage, guild), view=VerifyPanelView(self.storage, guild.id))
        await interaction.response.edit_message(
            embed=discord.Embed(
                title="✅ פאנל אימות נשלח",
                description=f"הפאנל נשלח ל-{target.mention}\n[קישור להודעה]({panel_msg.jump_url})",
                color=discord.Color.green(),
            ),
            view=None,
        )


class VerifyPanelChannelView(discord.ui.View):
    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__(timeout=120)
        self.add_item(_VerifyPanelChannelSelect(storage, guild_id))


class VerifyPanelView(discord.ui.View):
    def __init__(self, storage: ShopStorage, guild_id: Optional[int] = None):
        super().__init__(timeout=None)
        self.storage = storage
        self.guild_id = guild_id
        if guild_id is not None:
            label = str(storage.get_verify_settings(guild_id).get("button_label") or DEFAULT_VERIFY_BUTTON_LABEL)
            for item in self.children:
                if isinstance(item, discord.ui.Button) and item.custom_id == "verify_panel:verify":
                    item.label = label[:80]
                    break

    @discord.ui.button(label=DEFAULT_VERIFY_BUTTON_LABEL, style=discord.ButtonStyle.primary, custom_id="verify_panel:verify")
    async def verify_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        member = interaction.user
        if not guild or not isinstance(member, discord.Member):
            await interaction.response.send_message("האימות זמין רק מתוך השרת.", ephemeral=True)
            return

        vs = self.storage.get_verify_settings(guild.id)
        if not bool(vs.get("enabled", True)):
            await interaction.response.send_message("מערכת האימות כבויה כרגע.", ephemeral=True)
            return

        label = str(vs.get("button_label") or DEFAULT_VERIFY_BUTTON_LABEL)
        if button.label != label:
            button.label = label[:80]

        role_id = parse_int_id(vs.get("verified_role_id"))
        if not role_id:
            await interaction.response.send_message("לא הוגדר רול אימות עדיין. פנה לצוות.", ephemeral=True)
            return

        role = guild.get_role(role_id)
        if not role:
            await interaction.response.send_message("רול האימות לא נמצא. פנה לצוות.", ephemeral=True)
            return

        if role in member.roles:
            await interaction.response.send_message("אתה כבר מאומת ✅", ephemeral=True)
            return

        try:
            await member.add_roles(role, reason=f"Verified via panel by {member} ({member.id})")
        except discord.Forbidden:
            await interaction.response.send_message(
                "אין לי הרשאה להוסיף את הרול הזה. בדוק היררכיית רולים.",
                ephemeral=True,
            )
            return

        await send_log_embed(self.storage, guild, "verify", verify_log_embed(member, role))
        await interaction.response.send_message(f"אומתת בהצלחה וקיבלת את הרול {role.mention} ✅", ephemeral=True)


class VerifyAdminView(discord.ui.View):
    def __init__(self, storage: ShopStorage):
        super().__init__(timeout=None)
        self.storage = storage

    @discord.ui.button(label="🏷️ שם אימות", style=discord.ButtonStyle.secondary, custom_id="admin_menu:verify_name")
    async def set_verify_name(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        await interaction.response.send_modal(VerifyNameModal(self.storage, interaction.guild.id))

    @discord.ui.button(label="👮 רול אימות", style=discord.ButtonStyle.secondary, custom_id="admin_menu:verify_role")
    async def set_verify_role(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        vs = self.storage.get_verify_settings(interaction.guild.id)
        role_id = parse_int_id(vs.get("verified_role_id"))
        current = f"נוכחי: <@&{role_id}>" if role_id else "נוכחי: לא הוגדר"
        await interaction.response.send_message(
            embed=discord.Embed(
                title="👮 בחירת רול אימות",
                description=f"{current}\n\nבחר רול מהרשימה (אפס בחירות = ניקוי).",
                color=discord.Color.blurple(),
            ),
            view=VerifyRoleView(self.storage, interaction.guild.id),
            ephemeral=True,
        )

    @discord.ui.button(label="📝 טקסט פאנל", style=discord.ButtonStyle.secondary, custom_id="admin_menu:verify_text")
    async def set_verify_text(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        await interaction.response.send_modal(VerifyPanelTextModal(self.storage, interaction.guild.id))

    @discord.ui.button(label="📨 שלח פאנל", style=discord.ButtonStyle.success, custom_id="admin_menu:verify_send_panel")
    async def send_verify_panel(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        await interaction.response.send_message(
            embed=discord.Embed(
                title="📨 לאן לשלוח את פאנל האימות?",
                description="בחר ערוץ טקסט מהרשימה והפאנל יישלח מיד.",
                color=discord.Color.blurple(),
            ),
            view=VerifyPanelChannelView(self.storage, interaction.guild.id),
            ephemeral=True,
        )

    @discord.ui.button(label="🔁 הפעל/כבה", style=discord.ButtonStyle.primary, custom_id="admin_menu:verify_toggle")
    async def toggle_verify(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        if not guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        vs = self.storage.get_verify_settings(guild.id)
        enabled = bool(vs.get("enabled", True))
        new_state = not enabled
        self.storage.update_verify_settings(guild.id, enabled=new_state)
        mode = "פעיל" if new_state else "כבוי"
        await interaction.response.send_message(
            embed=discord.Embed(
                title="⚙️ מצב אימות עודכן",
                description=f"מצב נוכחי: **{mode}**",
                color=discord.Color.green(),
            ),
            ephemeral=True,
        )


class _WelcomeChannelSelect(discord.ui.ChannelSelect):
    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__(
            placeholder="בחר ערוץ לשליחת הודעות ברוכים הבאים...",
            channel_types=[discord.ChannelType.text],
            min_values=0,
            max_values=1,
        )
        self.storage = storage
        self.guild_id = guild_id

    async def callback(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if not guild:
            await interaction.response.send_message("שגיאה: לא מזוהה שרת.", ephemeral=True)
            return

        target = guild.get_channel(self.values[0].id) if self.values else None
        if target is not None and not isinstance(target, discord.TextChannel):
            await interaction.response.send_message("יש לבחור ערוץ טקסט תקין.", ephemeral=True)
            return

        self.storage.update_welcome_settings(self.guild_id, channel_id=target.id if target else None)
        desc = f"ערוץ הברוכים הבאים הוגדר ל-{target.mention}." if target else "ערוץ הברוכים הבאים נוקה."
        await interaction.response.edit_message(
            embed=discord.Embed(title="✅ ערוץ ברוכים הבאים עודכן", description=desc, color=discord.Color.green()),
            view=None,
        )


class WelcomeChannelView(discord.ui.View):
    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__(timeout=120)
        self.add_item(_WelcomeChannelSelect(storage, guild_id))


class _InviteChannelSelect(discord.ui.ChannelSelect):
    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__(
            placeholder="בחר ערוץ לשליחת עדכוני הזמנות...",
            channel_types=[discord.ChannelType.text],
            min_values=0,
            max_values=1,
        )
        self.storage = storage
        self.guild_id = guild_id

    async def callback(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if not guild:
            await interaction.response.send_message("שגיאה: לא מזוהה שרת.", ephemeral=True)
            return

        target = guild.get_channel(self.values[0].id) if self.values else None
        if target is not None and not isinstance(target, discord.TextChannel):
            await interaction.response.send_message("יש לבחור ערוץ טקסט תקין.", ephemeral=True)
            return

        self.storage.update_invite_settings(self.guild_id, channel_id=target.id if target else None)
        desc = f"ערוץ ההזמנות הוגדר ל-{target.mention}." if target else "ערוץ ההזמנות נוקה."
        await interaction.response.edit_message(
            embed=discord.Embed(title="✅ ערוץ הזמנות עודכן", description=desc, color=discord.Color.green()),
            view=None,
        )


class InviteChannelView(discord.ui.View):
    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__(timeout=120)
        self.add_item(_InviteChannelSelect(storage, guild_id))


class AddMaterialModal(discord.ui.Modal, title="הוספת חומר"):
    name_input = discord.ui.TextInput(
        label="שם החומר",
        placeholder="לדוגמה: Iron Ingot",
        max_length=50,
    )
    price_input = discord.ui.TextInput(
        label="מחיר",
        placeholder="לדוגמה: 24.99",
        max_length=20,
    )
    emoji_input = discord.ui.TextInput(
        label="אימוג'י (אופציונלי)",
        placeholder="לדוגמה: 🔩",
        required=False,
        max_length=10,
    )

    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__()
        self.storage = storage
        self.guild_id = guild_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        name = str(self.name_input.value).strip()
        raw_price = str(self.price_input.value).strip().replace(",", "")
        emoji = str(self.emoji_input.value).strip()

        try:
            price = float(raw_price)
            if price <= 0:
                raise ValueError
        except ValueError:
            await interaction.response.send_message(
                embed=discord.Embed(
                    title="מחיר לא תקין",
                    description="המחיר חייב להיות מספר גדול מ-0.",
                    color=discord.Color.red(),
                ),
                ephemeral=True,
            )
            return

        existed, material = self.storage.add_or_update_material(
            self.guild_id,
            Material(name=name, price=price, emoji=emoji),
        )

        action = "עודכן" if existed else "נוסף"
        await interaction.response.send_message(
            embed=discord.Embed(
                title=f"חומר {action}",
                description=(
                    f"{material.display_name()} נשמר במחיר **{money(material.price)}**."
                ),
                color=discord.Color.teal(),
            ),
            ephemeral=True,
        )


class RemoveMaterialModal(discord.ui.Modal, title="הסרת חומר"):
    name_input = discord.ui.TextInput(
        label="שם החומר",
        placeholder="יש להקליד את השם המדויק",
        max_length=50,
    )

    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__()
        self.storage = storage
        self.guild_id = guild_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        name = str(self.name_input.value).strip()
        removed = self.storage.remove_material(self.guild_id, name)

        if not removed:
            await interaction.response.send_message(
                embed=discord.Embed(
                    title="חומר לא נמצא",
                    description=f"לא קיים חומר בשם **{name}**.",
                    color=discord.Color.red(),
                ),
                ephemeral=True,
            )
            return

        await interaction.response.send_message(
            embed=discord.Embed(
                title="החומר הוסר",
                description=f"**{name}** הוסר מחנות השרת.",
                color=discord.Color.orange(),
            ),
            ephemeral=True,
        )


class TicketPanelSettingsModal(discord.ui.Modal, title="הגדרות מראה פאנל טיקטים"):
    panel_title_input = discord.ui.TextInput(
        label="כותרת הפאנל",
        placeholder="השאר ריק כדי לשמור על הכותרת הנוכחית",
        required=False,
        max_length=256,
    )
    panel_desc_input = discord.ui.TextInput(
        label="תיאור הפאנל",
        style=discord.TextStyle.paragraph,
        placeholder="השאר ריק כדי לשמור על התיאור הנוכחי",
        required=False,
        max_length=4000,
    )
    panel_footer_input = discord.ui.TextInput(
        label="פוטר הפאנל",
        placeholder="השאר ריק כדי לשמור על הפוטר הנוכחי",
        required=False,
        max_length=2048,
    )
    image_url_input = discord.ui.TextInput(
        label="כתובת תמונה - Thumbnail URL",
        placeholder="https://... (השאר ריק לשמור הנוכחי)",
        required=False,
        max_length=512,
    )

    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__()
        self.storage = storage
        self.guild_id = guild_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        title = str(self.panel_title_input.value).strip() or None
        desc = str(self.panel_desc_input.value).strip() or None
        footer = str(self.panel_footer_input.value).strip() or None
        image = str(self.image_url_input.value).strip() or None

        self.storage.update_ticket_settings(
            self.guild_id,
            panel_title=title if title else _UNSET,
            panel_description=desc if desc else _UNSET,
            panel_footer=footer if footer else _UNSET,
            image_url=image if image else _UNSET,
        )
        await interaction.response.send_message(
            embed=discord.Embed(
                title="✅ מראה הפאנל עודכן",
                description="שלח מחדש את הפאנל מהתפריט כדי שהשינויים יופיעו.",
                color=discord.Color.green(),
            ),
            ephemeral=True,
        )


class _StaffRoleSelect(discord.ui.RoleSelect):
    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__(placeholder="בחר רול צוות טיקטים...", min_values=0, max_values=1)
        self.storage = storage
        self.guild_id = guild_id

    async def callback(self, interaction: discord.Interaction) -> None:
        role = self.values[0] if self.values else None
        self.storage.update_ticket_settings(
            self.guild_id, staff_role_id=role.id if role else None
        )
        desc = f"רול הצוות הוגדר ל-{role.mention}" if role else "רול הצוות נוקה."
        await interaction.response.edit_message(
            embed=discord.Embed(title="✅ רול צוות עודכן", description=desc, color=discord.Color.green()),
            view=None,
        )


class TicketStaffRoleView(discord.ui.View):
    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__(timeout=120)
        self.add_item(_StaffRoleSelect(storage, guild_id))


class _ChannelCategorySelect(discord.ui.ChannelSelect):
    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__(
            placeholder="בחר קטגוריית ערוצים שבה ייפתחו הטיקטים...",
            channel_types=[discord.ChannelType.category],
            min_values=0,
            max_values=1,
        )
        self.storage = storage
        self.guild_id = guild_id

    async def callback(self, interaction: discord.Interaction) -> None:
        ch = self.values[0] if self.values else None
        resolved = interaction.guild.get_channel(ch.id) if ch and interaction.guild else None
        self.storage.update_ticket_settings(
            self.guild_id, category_id=resolved.id if resolved else None
        )
        desc = f"הטיקטים ייפתחו תחת: **{resolved.name}**" if resolved else "קטגוריית הערוצים נוקתה — הטיקטים ייפתחו בשרת הראשי."
        await interaction.response.edit_message(
            embed=discord.Embed(title="✅ קטגוריית ערוצים עודכנה", description=desc, color=discord.Color.green()),
            view=None,
        )


class TicketChannelCategoryView(discord.ui.View):
    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__(timeout=120)
        self.add_item(_ChannelCategorySelect(storage, guild_id))


class _PanelChannelSelect(discord.ui.ChannelSelect):
    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__(
            placeholder="בחר ערוץ לשליחת פאנל הטיקטים...",
            channel_types=[discord.ChannelType.text],
            min_values=1,
            max_values=1,
        )
        self.storage = storage
        self.guild_id = guild_id

    async def callback(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if not guild:
            await interaction.response.send_message("שגיאה: לא מזוהה שרת.", ephemeral=True)
            return
        target = guild.get_channel(self.values[0].id)
        if not isinstance(target, discord.TextChannel):
            await interaction.response.send_message("לא נמצא ערוץ טקסט תקין.", ephemeral=True)
            return
        self.storage.update_ticket_settings(self.guild_id, panel_channel_id=target.id)
        embed = ticket_panel_embed(self.storage, self.guild_id)
        panel_msg = await target.send(embed=embed, view=TicketPanelView(self.storage, self.guild_id))
        await interaction.response.edit_message(
            embed=discord.Embed(
                title="✅ פאנל הטיקטים נשלח",
                description=f"הפאנל נשלח ל-{target.mention}\n[קישור להודעה]({panel_msg.jump_url})",
                color=discord.Color.green(),
            ),
            view=None,
        )


class TicketPanelChannelView(discord.ui.View):
    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__(timeout=120)
        self.add_item(_PanelChannelSelect(storage, guild_id))


class TicketAddCategoryModal(discord.ui.Modal, title="הוספת קטגוריית טיקט"):
    key_input = discord.ui.TextInput(
        label="מזהה (אותיות/מספרים/-/_)",
        placeholder="לדוגמה: vip-support",
        max_length=50,
    )
    label_input = discord.ui.TextInput(
        label="שם תצוגה בתפריט",
        placeholder="לדוגמה: תמיכת VIP",
        max_length=100,
    )
    emoji_input = discord.ui.TextInput(
        label="אימוג'י (אופציונלי)",
        placeholder="לדוגמה: ⭐",
        required=False,
        max_length=10,
    )

    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__()
        self.storage = storage
        self.guild_id = guild_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        key = normalize_ticket_key(str(self.key_input.value))
        label = str(self.label_input.value).strip()
        emoji = str(self.emoji_input.value).strip()

        if not key:
            await interaction.response.send_message(
                "המזהה לא תקין. השתמש/י באותיות/מספרים ו- או _.", ephemeral=True,
            )
            return
        if not label:
            await interaction.response.send_message("חובה להזין שם תצוגה.", ephemeral=True)
            return

        try:
            existed, category = self.storage.add_or_update_ticket_category(
                self.guild_id, key=key, label=label, emoji=emoji,
            )
        except ValueError:
            await interaction.response.send_message(
                "אי אפשר להוסיף יותר מ-25 קטגוריות. מחק קטגוריה לפני הוספה.",
                ephemeral=True,
            )
            return

        action = "עודכנה" if existed else "נוספה"
        await interaction.response.send_message(
            embed=discord.Embed(
                title=f"✅ קטגוריה {action}",
                description=f"{emoji} {label} (`{key}`)\nשלח מחדש את הפאנל כדי שהשינויים יופיעו.",
                color=discord.Color.green(),
            ),
            ephemeral=True,
        )


class TicketRemoveCategoryModal(discord.ui.Modal, title="מחיקת קטגוריית טיקט"):
    key_input = discord.ui.TextInput(
        label="מזהה הקטגוריה למחיקה",
        placeholder="לדוגמה: vip-support",
        max_length=50,
    )

    def __init__(self, storage: ShopStorage, guild_id: int):
        super().__init__()
        self.storage = storage
        self.guild_id = guild_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        key = normalize_ticket_key(str(self.key_input.value))
        removed = self.storage.remove_ticket_category(self.guild_id, key)
        if not removed:
            await interaction.response.send_message(
                f"לא נמצאה קטגוריה עם המזהה `{key}`.", ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=discord.Embed(
                title="🗑️ קטגוריה נמחקה",
                description=f"הקטגוריה `{key}` הוסרה.\nשלח מחדש את הפאנל כדי שהשינויים יופיעו.",
                color=discord.Color.orange(),
            ),
            ephemeral=True,
        )


class AdminMenuView(discord.ui.View):
    def __init__(self, storage: ShopStorage):
        super().__init__(timeout=None)
        self.storage = storage

    @discord.ui.button(label="הוסף חומר", style=discord.ButtonStyle.success, emoji="➕", custom_id="admin_menu:add_material")
    async def add_material(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        await interaction.response.send_modal(AddMaterialModal(self.storage, interaction.guild.id))

    @discord.ui.button(label="הסר חומר", style=discord.ButtonStyle.danger, emoji="➖", custom_id="admin_menu:remove_material")
    async def remove_material(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        await interaction.response.send_modal(RemoveMaterialModal(self.storage, interaction.guild.id))

    @discord.ui.button(label="תצוגה מקדימה", style=discord.ButtonStyle.primary, emoji="🛒", custom_id="admin_menu:preview_shop")
    async def preview_shop(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        if not guild:
            return
        materials = self.storage.list_materials(guild.id)
        embed = build_materials_embed(self.storage, guild, materials)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(label="שם חנות", style=discord.ButtonStyle.secondary, emoji="🏷️", custom_id="admin_menu:set_shop_name")
    async def set_shop_name(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        await interaction.response.send_modal(ShopNameModal(self.storage, interaction.guild.id))

    @discord.ui.button(label="מטבע", style=discord.ButtonStyle.secondary, emoji="💱", custom_id="admin_menu:set_currency")
    async def set_currency(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        await interaction.response.send_modal(CurrencySymbolModal(self.storage, interaction.guild.id))

    @discord.ui.button(label="פומבי/פרטי עגלה", style=discord.ButtonStyle.secondary, emoji="👁️", custom_id="admin_menu:toggle_cart_public")
    async def toggle_cart_public(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        if not guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return

        current_public = guild_cart_public(self.storage, guild.id)
        new_public = not current_public
        self.storage.update_settings(guild.id, cart_public=new_public)
        mode = "פומבי בערוץ" if new_public else "פרטי (רק למשתמש)"
        await interaction.response.send_message(
            embed=discord.Embed(
                title="⚙️ תצוגת העגלה עודכנה",
                description=f"מצב נוכחי: **{mode}**",
                color=discord.Color.green(),
            ),
            ephemeral=True,
        )


class TicketAdminView(discord.ui.View):
    def __init__(self, storage: ShopStorage):
        super().__init__(timeout=None)
        self.storage = storage

    @discord.ui.button(label="📨 שלח פאנל טיקטים", style=discord.ButtonStyle.success, custom_id="admin_menu:send_ticket_panel")
    async def send_ticket_panel(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        view = TicketPanelChannelView(self.storage, interaction.guild.id)
        await interaction.response.send_message(
            embed=discord.Embed(
                title="📨 לאן לשלוח את הפאנל?",
                description="בחר ערוץ טקסט מהרשימה והפאנל יישלח מיד.",
                color=discord.Color.blurple(),
            ),
            view=view,
            ephemeral=True,
        )

    @discord.ui.button(label="🎨 מראה הפאנל", style=discord.ButtonStyle.secondary, custom_id="admin_menu:ticket_panel_settings")
    async def ticket_panel_settings(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        await interaction.response.send_modal(TicketPanelSettingsModal(self.storage, interaction.guild.id))

    @discord.ui.button(label="👮 רול צוות", style=discord.ButtonStyle.secondary, custom_id="admin_menu:ticket_staff_role")
    async def ticket_staff_role(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        view = TicketStaffRoleView(self.storage, interaction.guild.id)
        ts = self.storage.get_ticket_settings(interaction.guild.id)
        staff_id = parse_int_id(ts.get("staff_role_id"))
        current = f"נוכחי: <@&{staff_id}>" if staff_id else "נוכחי: לא הוגדר"
        await interaction.response.send_message(
            embed=discord.Embed(
                title="👮 רול צוות טיקטים",
                description=f"{current}\n\nבחר רול מהרשימה (אפס בחירות = נקה).",
                color=discord.Color.blurple(),
            ),
            view=view,
            ephemeral=True,
        )

    @discord.ui.button(label="📁 קטגוריית ערוצים", style=discord.ButtonStyle.secondary, custom_id="admin_menu:ticket_channel_category")
    async def ticket_channel_category(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        view = TicketChannelCategoryView(self.storage, interaction.guild.id)
        ts = self.storage.get_ticket_settings(interaction.guild.id)
        cat_id = parse_int_id(ts.get("category_id"))
        current = f"נוכחי: <#{cat_id}>" if cat_id else "נוכחי: לא הוגדרה"
        await interaction.response.send_message(
            embed=discord.Embed(
                title="📁 קטגוריית ערוצים לטיקטים",
                description=f"{current}\n\nבחר קטגוריית ערוץ שבה ייפתחו הטיקטים (אפס בחירות = בשרת הראשי).",
                color=discord.Color.blurple(),
            ),
            view=view,
            ephemeral=True,
        )

    @discord.ui.button(label="➕ קטגוריית טיקט", style=discord.ButtonStyle.success, custom_id="admin_menu:add_ticket_category")
    async def add_ticket_category_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        await interaction.response.send_modal(TicketAddCategoryModal(self.storage, interaction.guild.id))

    @discord.ui.button(label="➖ מחק קטגוריה", style=discord.ButtonStyle.danger, custom_id="admin_menu:remove_ticket_category")
    async def remove_ticket_category_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        await interaction.response.send_modal(TicketRemoveCategoryModal(self.storage, interaction.guild.id))

    @discord.ui.button(label="📋 קטגוריות טיקט", style=discord.ButtonStyle.secondary, custom_id="admin_menu:list_ticket_categories")
    async def list_ticket_categories_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        categories = self.storage.get_ticket_categories(interaction.guild.id)
        lines = [
            f"• {str(item.get('emoji') or '')} {str(item.get('label') or 'ללא שם')} (`{str(item.get('key') or 'unknown')}`)" .strip()
            for item in categories
        ]
        embed = discord.Embed(
            title="📂 קטגוריות טיקטים פעילות",
            description="\n".join(lines) if lines else "לא הוגדרו קטגוריות.",
            color=discord.Color.blurple(),
        )
        embed.set_footer(text=f'סה"כ {len(categories)}/25 קטגוריות')
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(label="♻️ אפס קטגוריות", style=discord.ButtonStyle.danger, custom_id="admin_menu:reset_ticket_categories")
    async def reset_ticket_categories_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        self.storage.reset_ticket_categories(interaction.guild.id)
        await interaction.response.send_message(
            embed=discord.Embed(
                title="♻️ קטגוריות אופסו",
                description="קטגוריות הטיקטים חזרו לברירת המחדל. שלח מחדש את הפאנל.",
                color=discord.Color.green(),
            ),
            ephemeral=True,
        )


class WelcomeAdminView(discord.ui.View):
    def __init__(self, storage: ShopStorage):
        super().__init__(timeout=None)
        self.storage = storage

    @discord.ui.button(label="🏷️ שם ברוכים הבאים", style=discord.ButtonStyle.secondary, custom_id="admin_menu:welcome_name")
    async def set_welcome_name(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        await interaction.response.send_modal(WelcomeNameModal(self.storage, interaction.guild.id))

    @discord.ui.button(label="📢 ערוץ ברוכים הבאים", style=discord.ButtonStyle.secondary, custom_id="admin_menu:welcome_channel")
    async def set_welcome_channel(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        ws = self.storage.get_welcome_settings(interaction.guild.id)
        channel_id = parse_int_id(ws.get("channel_id"))
        current = f"נוכחי: <#{channel_id}>" if channel_id else "נוכחי: לא הוגדר"
        await interaction.response.send_message(
            embed=discord.Embed(
                title="📢 בחירת ערוץ ברוכים הבאים",
                description=f"{current}\n\nבחר ערוץ מהרשימה (אפס בחירות = ניקוי).",
                color=discord.Color.blurple(),
            ),
            view=WelcomeChannelView(self.storage, interaction.guild.id),
            ephemeral=True,
        )

    @discord.ui.button(label="� ערוץ הזמנות", style=discord.ButtonStyle.secondary, custom_id="admin_menu:invite_channel")
    async def set_invite_channel(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        invite_settings = self.storage.get_invite_settings(interaction.guild.id)
        channel_id = parse_int_id(invite_settings.get("channel_id"))
        current = f"נוכחי: <#{channel_id}>" if channel_id else "נוכחי: לא הוגדר"
        await interaction.response.send_message(
            embed=discord.Embed(
                title="📨 בחירת ערוץ הזמנות",
                description=f"{current}\n\nבחר ערוץ ללוגי הזמנות (אפס בחירות = ניקוי).",
                color=discord.Color.blurple(),
            ),
            view=InviteChannelView(self.storage, interaction.guild.id),
            ephemeral=True,
        )

    @discord.ui.button(label="👁️ תצוגה מקדימה", style=discord.ButtonStyle.primary, custom_id="admin_menu:welcome_preview")
    async def preview_welcome(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        member = interaction.user
        if not guild or not isinstance(member, discord.Member):
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        await interaction.response.send_message(embed=welcome_embed(self.storage, guild, member), ephemeral=True)

    @discord.ui.button(label="🔁 הפעל/כבה ברוכים", style=discord.ButtonStyle.success, custom_id="admin_menu:welcome_toggle")
    async def toggle_welcome(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        if not guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        ws = self.storage.get_welcome_settings(guild.id)
        enabled = bool(ws.get("enabled", True))
        new_state = not enabled
        self.storage.update_welcome_settings(guild.id, enabled=new_state)
        mode = "פעיל" if new_state else "כבוי"
        await interaction.response.send_message(
            embed=discord.Embed(
                title="⚙️ מצב ברוכים הבאים עודכן",
                description=f"מצב נוכחי: **{mode}**",
                color=discord.Color.green(),
            ),
            ephemeral=True,
        )

    @discord.ui.button(label="🔁 הפעל/כבה הזמנות", style=discord.ButtonStyle.success, custom_id="admin_menu:invite_toggle")
    async def toggle_invites(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        if not guild:
            await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
            return
        invite_settings = self.storage.get_invite_settings(guild.id)
        enabled = bool(invite_settings.get("enabled", True))
        new_state = not enabled
        self.storage.update_invite_settings(guild.id, enabled=new_state)
        mode = "פעיל" if new_state else "כבוי"
        await interaction.response.send_message(
            embed=discord.Embed(
                title="⚙️ מצב מעקב הזמנות עודכן",
                description=f"מצב נוכחי: **{mode}**",
                color=discord.Color.green(),
            ),
            ephemeral=True,
        )


intents = discord.Intents.default()
intents.members = True
bot = commands.Bot(command_prefix="!", intents=intents)
storage = ShopStorage(DATA_FILE)


@bot.event
async def on_ready():
    bot.add_view(AdminMenuView(storage))
    bot.add_view(TicketAdminView(storage))
    bot.add_view(WelcomeAdminView(storage))
    bot.add_view(VerifyAdminView(storage))
    bot.add_view(VerifyPanelView(storage))
    bot.add_view(GiveawayJoinView(storage))
    bot.add_view(DropClaimView(storage))
    bot.add_view(TicketPanelView(storage))
    bot.add_view(TicketCloseView(storage))
    if not giveaway_watcher.is_running():
        giveaway_watcher.start()
    for guild in bot.guilds:
        await refresh_invite_cache_for_guild(guild)
    try:
        global_synced = await bot.tree.sync()
        guild_total = 0
        for guild in bot.guilds:
            guild_synced = await bot.tree.sync(guild=guild)
            guild_total += len(guild_synced)
        print(
            f"Logged in as {bot.user} | Synced {len(global_synced)} global command(s) | "
            f"{guild_total} guild command(s)"
        )
    except Exception as error:
        print(f"Failed to sync commands: {error}")


@tasks.loop(seconds=30)
async def giveaway_watcher():
    current_ts = now_unix()
    for guild in bot.guilds:
        giveaways = storage.get_giveaways(guild.id)
        for message_id_raw, giveaway in list(giveaways.items()):
            if not isinstance(giveaway, dict):
                continue
            if bool(giveaway.get("ended", False)):
                continue
            ends_at = int(giveaway.get("ends_at") or 0)
            if ends_at <= current_ts:
                try:
                    await conclude_giveaway(storage, guild, int(message_id_raw))
                except Exception:
                    continue


@giveaway_watcher.before_loop
async def before_giveaway_watcher():
    await bot.wait_until_ready()


@bot.event
async def on_member_join(member: discord.Member):
    inviter_id, invite_code = await resolve_inviter_for_join(member.guild)
    if inviter_id:
        storage.record_invite_join(member.guild.id, inviter_id, member.id)
        stats = storage.invite_stats_for_member(member.guild.id, inviter_id)
        await send_invite_track_embed(
            storage,
            member.guild,
            invite_track_embed(
                member=member,
                inviter_id=inviter_id,
                invite_code=invite_code,
                stats=stats,
                action="join",
            ),
        )

    ws = storage.get_welcome_settings(member.guild.id)
    if bool(ws.get("enabled", True)):
        channel_id = parse_int_id(ws.get("channel_id"))
        if channel_id:
            channel = member.guild.get_channel(channel_id)
            if isinstance(channel, discord.TextChannel):
                try:
                    await channel.send(embed=welcome_embed(storage, member.guild, member))
                except discord.Forbidden:
                    pass

    await send_log_embed(storage, member.guild, "member", member_log_embed(member, action="join"))


@bot.event
async def on_member_remove(member: discord.Member):
    inviter_id = storage.record_invite_leave(member.guild.id, member.id)
    if inviter_id:
        stats = storage.invite_stats_for_member(member.guild.id, inviter_id)
        await send_invite_track_embed(
            storage,
            member.guild,
            invite_track_embed(
                member=member,
                inviter_id=inviter_id,
                invite_code=None,
                stats=stats,
                action="leave",
            ),
        )

    await send_log_embed(storage, member.guild, "member", member_log_embed(member, action="leave"))


@bot.event
async def on_invite_create(invite: discord.Invite):
    guild = invite.guild
    if guild is not None:
        await refresh_invite_cache_for_guild(guild)


@bot.event
async def on_invite_delete(invite: discord.Invite):
    guild = invite.guild
    if guild is not None:
        await refresh_invite_cache_for_guild(guild)


def welcome_admin_embed(storage: ShopStorage, guild_id: int) -> discord.Embed:
    ws = storage.get_welcome_settings(guild_id)
    enabled = "פעיל" if bool(ws.get("enabled", True)) else "כבוי"
    channel_id = parse_int_id(ws.get("channel_id"))
    channel_str = f"<#{channel_id}>" if channel_id else "לא הוגדר"
    welcome_name = str(ws.get("name") or DEFAULT_WELCOME_NAME)

    invite_settings = storage.get_invite_settings(guild_id)
    invite_enabled = "פעיל" if bool(invite_settings.get("enabled", True)) else "כבוי"
    invite_channel_id = parse_int_id(invite_settings.get("channel_id"))
    invite_channel_str = f"<#{invite_channel_id}>" if invite_channel_id else "לא הוגדר"

    embed = discord.Embed(
        title="👋 ניהול מערכת ברוכים הבאים",
        description="הגדר שם תצוגה, ערוץ שליחה ומצב הפעלה.",
        color=discord.Color.blue(),
    )
    embed.add_field(name="🏷️ שם", value=welcome_name, inline=False)
    embed.add_field(name="📢 ערוץ ברוכים", value=channel_str, inline=True)
    embed.add_field(name="⚙️ מצב ברוכים", value=enabled, inline=True)
    embed.add_field(name="📨 ערוץ הזמנות", value=invite_channel_str, inline=True)
    embed.add_field(name="⚙️ מצב הזמנות", value=invite_enabled, inline=True)
    return embed


def verify_admin_embed(storage: ShopStorage, guild_id: int) -> discord.Embed:
    vs = storage.get_verify_settings(guild_id)
    enabled = "פעיל" if bool(vs.get("enabled", True)) else "כבוי"
    role_id = parse_int_id(vs.get("verified_role_id"))
    role_str = f"<@&{role_id}>" if role_id else "לא הוגדר"
    panel_channel_id = parse_int_id(vs.get("panel_channel_id"))
    panel_channel_str = f"<#{panel_channel_id}>" if panel_channel_id else "לא הוגדר"
    verify_name = str(vs.get("name") or DEFAULT_SHOP_NAME)
    button_label = str(vs.get("button_label") or DEFAULT_VERIFY_BUTTON_LABEL)

    embed = discord.Embed(
        title="✅ ניהול מערכת אימות",
        description="הגדר שם, רול, טקסט ושליחת פאנל אימות.",
        color=discord.Color.brand_green(),
    )
    embed.add_field(name="🏷️ שם", value=verify_name, inline=False)
    embed.add_field(name="👮 רול מאומת", value=role_str, inline=True)
    embed.add_field(name="📢 ערוץ פאנל", value=panel_channel_str, inline=True)
    embed.add_field(name="🔘 טקסט כפתור", value=button_label, inline=True)
    embed.add_field(name="⚙️ מצב", value=enabled, inline=True)
    return embed


def admin_menu_embed(storage: ShopStorage, guild_id: int) -> discord.Embed:
    cart_mode = "פומבי" if guild_cart_public(storage, guild_id) else "פרטי"
    currency_symbol = guild_currency_symbol(storage, guild_id)
    embed = discord.Embed(
        title=f"🛒 {guild_shop_name(storage, guild_id)} — ניהול חנות",
        description="נהל חומרים, שם חנות, מטבע ותצוגת עגלה.",
        color=discord.Color.gold(),
    )
    embed.add_field(name="💱 מטבע", value=currency_symbol, inline=True)
    embed.add_field(name="👁️ תצוגת עגלה", value=cart_mode, inline=True)
    embed.add_field(name="💡 טיפ", value="שמות חומרים ייחודיים ללא תלות באותיות גדולות/קטנות.", inline=False)
    return embed


def ticket_admin_embed(storage: ShopStorage, guild_id: int) -> discord.Embed:
    ts = storage.get_ticket_settings(guild_id)
    staff_id = parse_int_id(ts.get("staff_role_id"))
    cat_id = parse_int_id(ts.get("category_id"))
    categories = storage.get_ticket_categories(guild_id)
    panel_title = str(ts.get("panel_title") or DEFAULT_PANEL_TITLE)

    staff_str = f"<@&{staff_id}>" if staff_id else "לא הוגדר"
    cat_str = f"<#{cat_id}>" if cat_id else "לא הוגדרה"
    cats_preview = " | ".join(
        f"{str(c.get('emoji', ''))} {str(c.get('label', ''))}".strip() for c in categories[:4]
    )
    if len(categories) > 4:
        cats_preview += f" ועוד {len(categories) - 4}"

    embed = discord.Embed(
        title="🎫 ניהול מערכת טיקטים",
        description="הגדר צוות, קטגוריות, מראה הפאנל ושלח אותו לערוץ.",
        color=discord.Color.blurple(),
    )
    embed.add_field(name="👮 רול צוות", value=staff_str, inline=True)
    embed.add_field(name="📁 קטגוריית ערוצים", value=cat_str, inline=True)
    embed.add_field(name="🎨 כותרת פאנל", value=panel_title[:60], inline=False)
    embed.add_field(name=f"📂 קטגוריות טיקט ({len(categories)})", value=cats_preview or "ברירת מחדל", inline=False)
    return embed


@bot.tree.command(name="setup", description="יוצר קטגוריית ניהול פרטית עם ערוצי ניהול קבועים")
@app_commands.default_permissions(administrator=True)
async def setup(interaction: discord.Interaction):
    if not interaction.guild:
        await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
        return

    member = interaction.user
    if not isinstance(member, discord.Member) or not member.guild_permissions.administrator:
        await interaction.response.send_message(
            embed=discord.Embed(
                title="אין הרשאה",
                description="צריך הרשאת מנהל כדי להשתמש בפקודה הזאת.",
                color=discord.Color.red(),
            ),
            ephemeral=True,
        )
        return

    await interaction.response.defer(ephemeral=True)

    guild = interaction.guild
    category_name = "shop-management"
    logs_category_name = "shop-logs"
    ticket_management_channel_name = "⚙️・ticket-management"
    shopping_management_channel_name = "⚙️・shopping-management"
    welcome_management_channel_name = "⚙️・welcome-management"
    verify_management_channel_name = "⚙️・verify-management"
    giveaway_management_channel_name = "⚙️・giveaway-management"
    drop_management_channel_name = "⚙️・drop-management"
    verify_logs_channel_name = "🔧・verify-logs"
    ticket_logs_channel_name = "🔧・ticket-logs"
    member_logs_channel_name = "🔧・join-left-logs"

    category = discord.utils.get(guild.categories, name=category_name)
    if category is None:
        category = await guild.create_category(name=category_name, reason="Shop setup command")

    admin_overwrites = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
    }
    for role in guild.roles:
        if role.permissions.administrator:
            admin_overwrites[role] = discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
            )

    logs_category = discord.utils.get(guild.categories, name=logs_category_name)
    if logs_category is None:
        logs_category = await guild.create_category(name=logs_category_name, reason="Shop setup command")

    ticket_management_channel = discord.utils.get(
        guild.text_channels,
        name=ticket_management_channel_name,
        category=category,
    )
    if ticket_management_channel is None:
        ticket_management_channel = await guild.create_text_channel(
            name=ticket_management_channel_name,
            category=category,
            overwrites=admin_overwrites,
            topic="ערוץ ניהול טיקטים",
            reason="Shop setup command",
        )

    shopping_management_channel = discord.utils.get(
        guild.text_channels,
        name=shopping_management_channel_name,
        category=category,
    )
    if shopping_management_channel is None:
        shopping_management_channel = await guild.create_text_channel(
            name=shopping_management_channel_name,
            category=category,
            overwrites=admin_overwrites,
            topic="ערוץ ניהול קניות ועגלה",
            reason="Shop setup command",
        )

    welcome_management_channel = discord.utils.get(
        guild.text_channels,
        name=welcome_management_channel_name,
        category=category,
    )
    if welcome_management_channel is None:
        welcome_management_channel = await guild.create_text_channel(
            name=welcome_management_channel_name,
            category=category,
            overwrites=admin_overwrites,
            topic="ערוץ ניהול הודעות ברוכים הבאים",
            reason="Shop setup command",
        )

    verify_management_channel = discord.utils.get(
        guild.text_channels,
        name=verify_management_channel_name,
        category=category,
    )
    if verify_management_channel is None:
        verify_management_channel = await guild.create_text_channel(
            name=verify_management_channel_name,
            category=category,
            overwrites=admin_overwrites,
            topic="ערוץ ניהול מערכת אימות",
            reason="Shop setup command",
        )

    giveaway_management_channel = discord.utils.get(
        guild.text_channels,
        name=giveaway_management_channel_name,
        category=category,
    )
    if giveaway_management_channel is None:
        giveaway_management_channel = await guild.create_text_channel(
            name=giveaway_management_channel_name,
            category=category,
            overwrites=admin_overwrites,
            topic="ערוץ ניהול הגרלות",
            reason="Shop setup command",
        )

    drop_management_channel = discord.utils.get(
        guild.text_channels,
        name=drop_management_channel_name,
        category=category,
    )
    if drop_management_channel is None:
        drop_management_channel = await guild.create_text_channel(
            name=drop_management_channel_name,
            category=category,
            overwrites=admin_overwrites,
            topic="ערוץ ניהול Drop — הראשון שלוחץ זוכה!",
            reason="Shop setup command",
        )

    verify_logs_channel = discord.utils.get(
        guild.text_channels,
        name=verify_logs_channel_name,
        category=logs_category,
    )
    if verify_logs_channel is None:
        verify_logs_channel = await guild.create_text_channel(
            name=verify_logs_channel_name,
            category=logs_category,
            overwrites=admin_overwrites,
            topic="לוגים של אימות משתמשים",
            reason="Shop setup command",
        )

    ticket_logs_channel = discord.utils.get(
        guild.text_channels,
        name=ticket_logs_channel_name,
        category=logs_category,
    )
    if ticket_logs_channel is None:
        ticket_logs_channel = await guild.create_text_channel(
            name=ticket_logs_channel_name,
            category=logs_category,
            overwrites=admin_overwrites,
            topic="לוגים של פתיחה/סגירה/מחיקת טיקטים",
            reason="Shop setup command",
        )

    member_logs_channel = discord.utils.get(
        guild.text_channels,
        name=member_logs_channel_name,
        category=logs_category,
    )
    if member_logs_channel is None:
        member_logs_channel = await guild.create_text_channel(
            name=member_logs_channel_name,
            category=logs_category,
            overwrites=admin_overwrites,
            topic="לוגים של הצטרפות/עזיבה",
            reason="Shop setup command",
        )

    storage.update_ticket_settings(
        guild.id,
        category_id=category.id,
    )
    storage.update_log_settings(
        guild.id,
        category_id=logs_category.id,
        verify_log_channel_id=verify_logs_channel.id,
        ticket_log_channel_id=ticket_logs_channel.id,
        member_log_channel_id=member_logs_channel.id,
    )
    invite_settings = storage.get_invite_settings(guild.id)
    if parse_int_id(invite_settings.get("channel_id")) is None:
        storage.update_invite_settings(guild.id, channel_id=member_logs_channel.id)

    await shopping_management_channel.send(embed=admin_menu_embed(storage, guild.id), view=AdminMenuView(storage))
    await ticket_management_channel.send(embed=ticket_admin_embed(storage, guild.id), view=TicketAdminView(storage))
    await welcome_management_channel.send(embed=welcome_admin_embed(storage, guild.id), view=WelcomeAdminView(storage))
    await verify_management_channel.send(embed=verify_admin_embed(storage, guild.id), view=VerifyAdminView(storage))
    await giveaway_management_channel.send(
        embed=discord.Embed(
            title="🎉 ניהול הגרלות",
            description=(
                "הפקודות לניהול הגרלות:\n"
                "• /giveaway_create - יצירת הגרלה\n"
                "• /giveaway_end - סיום ידני\n"
                "• /giveaway_reroll - בחירת זוכים מחדש"
            ),
            color=discord.Color.magenta(),
        )
    )

    await drop_management_channel.send(
        embed=discord.Embed(
            title="🧱 ניהול Drop",
            description=(
                "הפקודות לניהול מערכת ה-Drop:\n"
                "• `/drop_create prize [required_role] [channel]` — יצירת Drop חדש\n"
                "• `/drop_cancel message_id` — ביטול Drop פעיל\n\n"
                "🎯 **איך עובד?**\n"
                "הראשון עם הרול המתאים שלוחץ על הכפתור — זוכה בפרס!"
            ),
            color=discord.Color.from_rgb(249, 115, 22),
        )
    )

    await shopping_management_channel.send(
        embed=discord.Embed(
            title="🛒 ניהול קניות ועגלה",
            description="כאן מנהלים את החנות דרך /admin_menu ובודקים פקודות עגלה (/cart, /cart_add, /cart_remove).",
            color=discord.Color.green(),
        )
    )

    await interaction.followup.send(
        embed=discord.Embed(
            title="ההגדרה הושלמה",
            description=(
                f"נוצרה קטגוריה: **{category.name}**\n"
                f"ערוץ ניהול טיקטים: {ticket_management_channel.mention}\n"
                f"ערוץ ניהול עגלה: {shopping_management_channel.mention}\n"
                f"ערוץ ניהול ברוכים הבאים: {welcome_management_channel.mention}\n"
                f"ערוץ ניהול אימות: {verify_management_channel.mention}\n"
                f"ערוץ ניהול הגרלות: {giveaway_management_channel.mention}\n"
                f"ערוץ ניהול Drop: {drop_management_channel.mention}\n\n"
                f"קטגוריית לוגים: **{logs_category.name}**\n"
                f"לוג אימות: {verify_logs_channel.mention}\n"
                f"לוג טיקטים: {ticket_logs_channel.mention}\n"
                f"לוג הצטרפות/עזיבה: {member_logs_channel.mention}"
            ),
            color=discord.Color.green(),
        ),
        ephemeral=True,
    )


@bot.tree.command(name="ticket_setup", description="יצירת פאנל טיקטים עם תפריט בחירת קטגוריות")
@app_commands.default_permissions(administrator=True)
@app_commands.describe(
    channel="ערוץ לשליחת הפאנל (אם ריק, הערוץ הנוכחי)",
    staff_role="רול צוות שיראה את כל הטיקטים",
    category="קטגוריה שבה ייפתחו ערוצי הטיקט",
    image_url="תמונה קטנה לפאנל (Thumbnail URL)",
    panel_title="כותרת האמבד של הפאנל",
    panel_description="תיאור האמבד של הפאנל",
    panel_footer="פוטר האמבד של הפאנל",
)
async def ticket_setup(
    interaction: discord.Interaction,
    channel: Optional[discord.TextChannel] = None,
    staff_role: Optional[discord.Role] = None,
    category: Optional[discord.CategoryChannel] = None,
    image_url: Optional[str] = None,
    panel_title: Optional[str] = None,
    panel_description: Optional[str] = None,
    panel_footer: Optional[str] = None,
):
    guild = interaction.guild
    actor = interaction.user

    if not guild or not isinstance(actor, discord.Member):
        await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
        return

    if not actor.guild_permissions.administrator:
        await interaction.response.send_message(
            embed=discord.Embed(
                title="אין הרשאה",
                description="רק אדמין יכול להגדיר פאנל טיקטים.",
                color=discord.Color.red(),
            ),
            ephemeral=True,
        )
        return

    panel_channel = channel
    if panel_channel is None and isinstance(interaction.channel, discord.TextChannel):
        panel_channel = interaction.channel

    if panel_channel is None:
        await interaction.response.send_message("לא הצלחתי לזהות ערוץ טקסט לשליחת הפאנל.", ephemeral=True)
        return

    storage.update_ticket_settings(
        guild.id,
        staff_role_id=staff_role.id if staff_role else _UNSET,
        category_id=category.id if category else _UNSET,
        panel_channel_id=panel_channel.id,
        image_url=image_url.strip() if image_url else _UNSET,
        panel_title=panel_title.strip() if panel_title else _UNSET,
        panel_description=panel_description.strip() if panel_description else _UNSET,
        panel_footer=panel_footer.strip() if panel_footer else _UNSET,
    )

    embed = ticket_panel_embed(storage, guild.id)
    panel_message = await panel_channel.send(embed=embed, view=TicketPanelView(storage, guild.id))

    await interaction.response.send_message(
        embed=discord.Embed(
            title="✅ פאנל הטיקטים נשלח",
            description=(
                f"הפאנל נשלח לערוץ {panel_channel.mention}.\n"
                f"קישור להודעה: {panel_message.jump_url}"
            ),
            color=discord.Color.green(),
        ),
        ephemeral=True,
    )


@bot.tree.command(name="reset_all", description="מאפס הכל בשרת ומאפשר התחלה מחדש עם setup")
@app_commands.default_permissions(administrator=True)
@app_commands.describe(confirm="כתבו RESET כדי לאשר איפוס מלא")
async def reset_all(interaction: discord.Interaction, confirm: str):
    guild = interaction.guild
    actor = interaction.user

    if not guild or not isinstance(actor, discord.Member):
        await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
        return

    if not actor.guild_permissions.administrator:
        await interaction.response.send_message("רק אדמין יכול לבצע איפוס מלא.", ephemeral=True)
        return

    if confirm.strip().upper() != "RESET":
        await interaction.response.send_message(
            "כדי למנוע טעות, יש להריץ שוב את הפקודה עם confirm: RESET",
            ephemeral=True,
        )
        return

    await interaction.response.defer(ephemeral=True)

    deleted_channels = 0
    deleted_categories = 0
    target_categories = ["shop-management", "shop-logs"]

    for category_name in target_categories:
        category = discord.utils.get(guild.categories, name=category_name)
        if category is None:
            continue

        for channel in list(category.channels):
            try:
                await channel.delete(reason=f"Full reset by {actor} ({actor.id})")
                deleted_channels += 1
            except (discord.Forbidden, discord.HTTPException):
                continue

        try:
            await category.delete(reason=f"Full reset by {actor} ({actor.id})")
            deleted_categories += 1
        except (discord.Forbidden, discord.HTTPException):
            continue

    storage.reset_guild_data(guild.id)

    await interaction.followup.send(
        embed=discord.Embed(
            title="🧹 האיפוס הושלם",
            description=(
                "כל נתוני הבוט בשרת אופסו (חנות, עגלה, טיקטים, ברוכים הבאים, אימות ולוגים).\n"
                f"נמחקו {deleted_channels} ערוצים ו-{deleted_categories} קטגוריות של setup.\n"
                "כעת אפשר להריץ /setup מחדש."
            ),
            color=discord.Color.orange(),
        ),
        ephemeral=True,
    )


@bot.tree.command(name="giveaway_create", description="יצירת הגרלה עם כפתור הצטרפות")
@app_commands.default_permissions(administrator=True)
@app_commands.describe(
    prize="שם הפרס",
    duration="משך זמן: לדוגמה 30m או 2h או 1d2h",
    winners="כמות זוכים",
    channel="ערוץ פרסום ההגרלה (אם ריק - הערוץ הנוכחי)",
)
async def giveaway_create(
    interaction: discord.Interaction,
    prize: str,
    duration: str,
    winners: app_commands.Range[int, 1, 20] = 1,
    channel: Optional[discord.TextChannel] = None,
):
    guild = interaction.guild
    actor = interaction.user
    if not guild or not isinstance(actor, discord.Member):
        await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
        return
    if not actor.guild_permissions.administrator:
        await interaction.response.send_message("רק אדמין יכול ליצור הגרלה.", ephemeral=True)
        return

    duration_seconds = parse_duration_to_seconds(duration)
    if duration_seconds is None:
        await interaction.response.send_message(
            "פורמט זמן לא תקין. דוגמאות: 30m, 2h, 1d2h, 45s",
            ephemeral=True,
        )
        return

    target_channel = channel
    if target_channel is None and isinstance(interaction.channel, discord.TextChannel):
        target_channel = interaction.channel
    if target_channel is None:
        await interaction.response.send_message("לא הצלחתי לזהות ערוץ טקסט.", ephemeral=True)
        return

    ends_at = now_unix() + duration_seconds
    giveaway_data: Dict[str, object] = {
        "prize": prize[:200],
        "host_id": actor.id,
        "channel_id": target_channel.id,
        "winner_count": int(winners),
        "ends_at": ends_at,
        "participants": [],
        "ended": False,
        "created_at": now_unix(),
    }

    view = GiveawayJoinView(storage)
    message = await target_channel.send(embed=giveaway_embed(guild, giveaway_data), view=view)
    storage.upsert_giveaway(guild.id, message.id, giveaway_data)

    await interaction.response.send_message(
        embed=discord.Embed(
            title="✅ ההגרלה נוצרה",
            description=(
                f"ההגרלה נשלחה לערוץ {target_channel.mention}.\n"
                f"🔗 [קישור להודעת ההגרלה]({message.jump_url})"
            ),
            color=discord.Color.green(),
        ),
        ephemeral=True,
    )


@bot.tree.command(name="giveaway_end", description="סיום ידני של הגרלה לפי Message ID")
@app_commands.default_permissions(administrator=True)
@app_commands.describe(message_id="ה-Message ID של הודעת ההגרלה")
async def giveaway_end(interaction: discord.Interaction, message_id: str):
    guild = interaction.guild
    actor = interaction.user
    if not guild or not isinstance(actor, discord.Member):
        await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
        return
    if not actor.guild_permissions.administrator:
        await interaction.response.send_message("רק אדמין יכול לסיים הגרלה.", ephemeral=True)
        return
    if not message_id.isdigit():
        await interaction.response.send_message("הערך של message_id חייב להיות מספר.", ephemeral=True)
        return

    done = await conclude_giveaway(storage, guild, int(message_id), ended_by=actor)
    if not done:
        await interaction.response.send_message("לא נמצאה הגרלה פעילה עם ה-Message ID הזה.", ephemeral=True)
        return

    await interaction.response.send_message("✅ ההגרלה נסגרה בהצלחה.", ephemeral=True)


@bot.tree.command(name="giveaway_reroll", description="בחירת זוכים חדשים להגרלה שהסתיימה")
@app_commands.default_permissions(administrator=True)
@app_commands.describe(message_id="ה-Message ID של ההגרלה", winners="כמות זוכים חדשה")
async def giveaway_reroll(interaction: discord.Interaction, message_id: str, winners: app_commands.Range[int, 1, 20] = 1):
    guild = interaction.guild
    actor = interaction.user
    if not guild or not isinstance(actor, discord.Member):
        await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
        return
    if not actor.guild_permissions.administrator:
        await interaction.response.send_message("רק אדמין יכול לבצע בחירת זוכים מחדש.", ephemeral=True)
        return
    if not message_id.isdigit():
        await interaction.response.send_message("הערך של message_id חייב להיות מספר.", ephemeral=True)
        return

    giveaway = storage.get_giveaway(guild.id, int(message_id))
    if not giveaway or not bool(giveaway.get("ended", False)):
        await interaction.response.send_message("אפשר לבצע בחירת זוכים מחדש רק להגרלה שהסתיימה.", ephemeral=True)
        return

    participants_raw = giveaway.get("participants")
    participants = [int(uid) for uid in participants_raw] if isinstance(participants_raw, list) else []
    if not participants:
        await interaction.response.send_message("אין משתתפים להגרלה הזאת.", ephemeral=True)
        return

    new_winners = random.sample(participants, k=min(int(winners), len(participants)))
    giveaway["winner_ids"] = new_winners
    giveaway["winner_count"] = int(winners)
    storage.upsert_giveaway(guild.id, int(message_id), giveaway)

    winner_mentions = " ".join(f"<@{uid}>" for uid in new_winners)
    channel_id = parse_int_id(giveaway.get("channel_id"))
    channel = guild.get_channel(channel_id) if channel_id else None
    if isinstance(channel, discord.TextChannel):
        try:
            await channel.send(f"🔁 בחירת זוכים מחדש על ידי {actor.mention}: {winner_mentions}")
        except (discord.Forbidden, discord.HTTPException):
            pass

    await interaction.response.send_message(f"✅ זוכים חדשים: {winner_mentions}", ephemeral=True)


# ─────────────────────────────────────────────────────────────────────────────
# Drop slash commands
# ─────────────────────────────────────────────────────────────────────────────

@bot.tree.command(name="drop_create", description="יצירת Drop — הראשון שלוחץ זוכה בפרס!")
@app_commands.default_permissions(administrator=True)
@app_commands.describe(
    prize="מה הפרס? (לדוגמה: 500K, חרב אגדי, VIP)",
    required_role="רול נדרש לתפיסת הדרופ (ריק = כולם יכולים)",
    channel="ערוץ לשליחת ה-Drop (ריק = הערוץ הנוכחי)",
)
async def drop_create(
    interaction: discord.Interaction,
    prize: str,
    required_role: Optional[discord.Role] = None,
    channel: Optional[discord.TextChannel] = None,
):
    guild = interaction.guild
    actor = interaction.user
    if not guild or not isinstance(actor, discord.Member):
        await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
        return

    if not actor.guild_permissions.administrator:
        await interaction.response.send_message(
            embed=discord.Embed(
                title="❌ אין הרשאה",
                description="רק אדמין יכול ליצור Drop.",
                color=discord.Color.red(),
            ),
            ephemeral=True,
        )
        return

    target_channel = channel or (interaction.channel if isinstance(interaction.channel, discord.TextChannel) else None)
    if target_channel is None:
        await interaction.response.send_message("לא הצלחתי לזהות ערוץ לשליחה.", ephemeral=True)
        return

    await interaction.response.defer(ephemeral=True)

    drop_data: Dict[str, object] = {
        "prize": prize.strip(),
        "claimed": False,
        "winner_id": None,
        "required_role_id": required_role.id if required_role else None,
        "channel_id": target_channel.id,
        "creator_id": actor.id,
    }

    view = DropClaimView(storage)
    sent_message = await target_channel.send(
        embed=drop_embed(guild, drop_data, claimed=False),
        view=view,
    )

    storage.upsert_drop(guild.id, sent_message.id, drop_data)

    role_info = f" | רול נדרש: {required_role.mention}" if required_role else ""
    await interaction.followup.send(
        embed=discord.Embed(
            title="✅ Drop נוצר בהצלחה!",
            description=f"פרס: **{prize}**{role_info}\nנשלח בערוץ: {target_channel.mention}",
            color=discord.Color.green(),
        ),
        ephemeral=True,
    )


@bot.tree.command(name="drop_cancel", description="ביטול Drop פעיל לפי מזהה הודעה")
@app_commands.default_permissions(administrator=True)
@app_commands.describe(message_id="מזהה ההודעה של ה-Drop לביטול")
async def drop_cancel(interaction: discord.Interaction, message_id: str):
    guild = interaction.guild
    actor = interaction.user
    if not guild or not isinstance(actor, discord.Member):
        await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
        return

    if not actor.guild_permissions.administrator:
        await interaction.response.send_message("רק אדמין יכול לבטל Drop.", ephemeral=True)
        return

    mid = parse_int_id(message_id)
    if not mid:
        await interaction.response.send_message("מזהה הודעה לא תקין.", ephemeral=True)
        return

    drop = storage.get_drop(guild.id, mid)
    if not drop:
        await interaction.response.send_message("לא נמצא Drop פעיל עם המזהה הזה.", ephemeral=True)
        return

    storage.remove_drop(guild.id, mid)

    channel_id = parse_int_id(drop.get("channel_id"))
    if channel_id:
        ch = guild.get_channel(channel_id)
        if isinstance(ch, discord.TextChannel):
            try:
                msg = await ch.fetch_message(mid)
                cancelled_embed = discord.Embed(
                    title="🚫 Drop בוטל",
                    description=f"ה-Drop עבור **{drop.get('prize')}** בוטל על ידי אדמין.",
                    color=discord.Color.red(),
                )
                await msg.edit(embed=cancelled_embed, view=None)
            except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                pass

    await interaction.response.send_message(
        f"✅ ה-Drop בוטל בהצלחה.", ephemeral=True
    )


@bot.tree.command(name="invites", description="הצגת סטטיסטיקת ההזמנות שלך או של משתמש אחר")
@app_commands.describe(member="השאר ריק כדי לראות את שלך, או בחר משתמש")
async def invites(interaction: discord.Interaction, member: Optional[discord.Member] = None):
    guild = interaction.guild
    if not guild:
        await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
        return

    target = member or interaction.user
    if not isinstance(target, discord.Member):
        await interaction.response.send_message("לא הצלחתי לזהות משתמש.", ephemeral=True)
        return

    stats = storage.invite_stats_for_member(guild.id, target.id)
    invited_by_id = storage.inviter_for_member(guild.id, target.id)
    invited_by = f"<@{invited_by_id}>" if invited_by_id else "לא ידוע"

    embed = discord.Embed(
        title=f"📨 סטטיסטיקת הזמנות - {target.display_name}",
        color=discord.Color.blurple(),
    )
    embed.add_field(name="סה\"כ הזמנות", value=str(stats.get("invites", 0)), inline=True)
    embed.add_field(name="כניסות", value=str(stats.get("joins", 0)), inline=True)
    embed.add_field(name="יציאות", value=str(stats.get("leaves", 0)), inline=True)
    embed.add_field(name="הוזמן על ידי", value=invited_by, inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="admin_menu", description="פותח תפריט ניהול לחנות")
@app_commands.default_permissions(administrator=True)
async def admin_menu(interaction: discord.Interaction):
    if not interaction.guild:
        await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
        return

    member = interaction.user
    if not isinstance(member, discord.Member) or not member.guild_permissions.administrator:
        await interaction.response.send_message(
            embed=discord.Embed(
                title="אין הרשאה",
                description="צריך הרשאת מנהל כדי להשתמש בתפריט הזה.",
                color=discord.Color.red(),
            ),
            ephemeral=True,
        )
        return

    await interaction.response.send_message(
        embed=admin_menu_embed(storage, interaction.guild.id),
        view=AdminMenuView(storage),
        ephemeral=True,
    )


@bot.tree.command(name="ticket_categories", description="הצגת קטגוריות הטיקטים הפעילות")
@app_commands.default_permissions(administrator=True)
async def ticket_categories(interaction: discord.Interaction):
    guild = interaction.guild
    actor = interaction.user
    if not guild or not isinstance(actor, discord.Member):
        await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
        return
    if not actor.guild_permissions.administrator:
        await interaction.response.send_message("רק אדמין יכול לראות את רשימת הקטגוריות.", ephemeral=True)
        return

    categories = storage.get_ticket_categories(guild.id)
    lines = []
    for item in categories:
        emoji = str(item.get("emoji") or "")
        label = str(item.get("label") or "ללא שם")
        key = str(item.get("key") or "unknown")
        lines.append(f"• {emoji} {label} (`{key}`)".strip())

    embed = discord.Embed(
        title="📂 קטגוריות טיקטים",
        description="\n".join(lines) if lines else "לא הוגדרו קטגוריות.",
        color=discord.Color.blurple(),
    )
    embed.set_footer(text="מקסימום 25 קטגוריות. פתח/י מחדש את הפאנל אחרי עדכון.")
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="ticket_category_add", description="הוספה או עדכון קטגוריית טיקט")
@app_commands.default_permissions(administrator=True)
@app_commands.describe(
    key="מזהה ייחודי (אותיות/מספרים/-/_)",
    label="טקסט שמופיע בתפריט",
    emoji="אימוג'י אופציונלי",
)
async def ticket_category_add(
    interaction: discord.Interaction,
    key: str,
    label: str,
    emoji: Optional[str] = None,
):
    guild = interaction.guild
    actor = interaction.user
    if not guild or not isinstance(actor, discord.Member):
        await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
        return
    if not actor.guild_permissions.administrator:
        await interaction.response.send_message("רק אדמין יכול לנהל קטגוריות.", ephemeral=True)
        return

    normalized_key = normalize_ticket_key(key)
    if not normalized_key:
        await interaction.response.send_message(
            "המזהה לא תקין. השתמש/י באותיות/מספרים וסימנים - או _.",
            ephemeral=True,
        )
        return

    clean_label = label.strip()
    if not clean_label:
        await interaction.response.send_message("חובה להזין שם תצוגה לקטגוריה.", ephemeral=True)
        return

    try:
        existed, category = storage.add_or_update_ticket_category(
            guild.id,
            key=normalized_key,
            label=clean_label,
            emoji=(emoji or "").strip(),
        )
    except ValueError:
        await interaction.response.send_message(
            "אי אפשר להוסיף יותר מ-25 קטגוריות. מחק קטגוריה קיימת לפני הוספה.",
            ephemeral=True,
        )
        return

    action = "עודכנה" if existed else "נוספה"
    await interaction.response.send_message(
        embed=discord.Embed(
            title=f"✅ קטגוריה {action}",
            description=f"{category.get('emoji', '')} {category['label']} (`{category['key']}`)",
            color=discord.Color.green(),
        ),
        ephemeral=True,
    )


@bot.tree.command(name="ticket_category_remove", description="מחיקת קטגוריית טיקט לפי מזהה")
@app_commands.default_permissions(administrator=True)
@app_commands.describe(key="מזהה קטגוריה למחיקה")
async def ticket_category_remove(interaction: discord.Interaction, key: str):
    guild = interaction.guild
    actor = interaction.user
    if not guild or not isinstance(actor, discord.Member):
        await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
        return
    if not actor.guild_permissions.administrator:
        await interaction.response.send_message("רק אדמין יכול לנהל קטגוריות.", ephemeral=True)
        return

    removed = storage.remove_ticket_category(guild.id, key)
    if not removed:
        await interaction.response.send_message("לא נמצאה קטגוריה עם המזהה הזה.", ephemeral=True)
        return

    await interaction.response.send_message(
        embed=discord.Embed(
            title="🗑️ קטגוריה נמחקה",
            description="הקטגוריה הוסרה. אם הפאנל כבר נשלח, שלח/י אותו מחדש עם /ticket_setup.",
            color=discord.Color.orange(),
        ),
        ephemeral=True,
    )


@bot.tree.command(name="ticket_categories_reset", description="איפוס קטגוריות הטיקטים לברירת מחדל")
@app_commands.default_permissions(administrator=True)
async def ticket_categories_reset(interaction: discord.Interaction):
    guild = interaction.guild
    actor = interaction.user
    if not guild or not isinstance(actor, discord.Member):
        await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
        return
    if not actor.guild_permissions.administrator:
        await interaction.response.send_message("רק אדמין יכול לאפס קטגוריות.", ephemeral=True)
        return

    storage.reset_ticket_categories(guild.id)
    await interaction.response.send_message(
        embed=discord.Embed(
            title="♻️ קטגוריות אופסו",
            description="קטגוריות הטיקטים חזרו לברירת המחדל. מומלץ לשלוח פאנל מחדש עם /ticket_setup.",
            color=discord.Color.green(),
        ),
        ephemeral=True,
    )


@bot.tree.command(name="materials", description="הצגת כל החומרים הזמינים בשרת")
async def materials(interaction: discord.Interaction):
    if not interaction.guild:
        await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
        return

    mats = storage.list_materials(interaction.guild.id)
    await interaction.response.send_message(embed=build_materials_embed(storage, interaction.guild, mats))


@bot.tree.command(name="cart", description="פתיחת תפריט קנייה מהיר")
async def cart(interaction: discord.Interaction):
    if not interaction.guild:
        await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
        return

    mats = storage.list_materials(interaction.guild.id)
    if not mats:
        await interaction.response.send_message(
            embed=discord.Embed(
                title="📭 אין חומרים לקנייה",
                description="כרגע אין מוצרים בחנות. מנהל יכול להוסיף דרך /admin_menu.",
                color=discord.Color.red(),
            ),
            ephemeral=False,
        )
        return

    view = CartMenuView(storage, interaction.guild.id, interaction.user.id, mats)
    cart_public = guild_cart_public(storage, interaction.guild.id)
    await interaction.response.send_message(
        embed=build_cart_shop_embed(storage, interaction.guild, view.materials, view.selected_key),
        view=view,
        ephemeral=not cart_public,
    )


@bot.tree.command(name="cart_add", description="הוספת חומר לעגלה")
@app_commands.describe(material="שם החומר", quantity="כמות להוספה")
async def cart_add(interaction: discord.Interaction, material: str, quantity: app_commands.Range[int, 1, 999]):
    if not interaction.guild:
        await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
        return

    exists = storage.add_to_cart(interaction.guild.id, interaction.user.id, material, quantity)
    if not exists:
        await interaction.response.send_message(
            embed=discord.Embed(
                title="❌ חומר לא נמצא",
                description="החומר הזה לא קיים. אפשר להשתמש ב-/materials כדי לראות מה זמין.",
                color=discord.Color.red(),
            ),
            ephemeral=not guild_cart_public(storage, interaction.guild.id),
        )
        return

    await interaction.response.send_message(
        embed=discord.Embed(
            title="✅ נוסף לעגלה",
            description=f"🛍️ נוסף לעגלה: **{quantity}x {material}**.",
            color=discord.Color.green(),
        ),
        ephemeral=not guild_cart_public(storage, interaction.guild.id),
    )


@bot.tree.command(name="cart_remove", description="הסרת חומר או כמות מהעגלה")
@app_commands.describe(material="שם החומר", quantity="השאר ריק כדי להסיר את כל אותו פריט")
async def cart_remove(interaction: discord.Interaction, material: str, quantity: Optional[app_commands.Range[int, 1, 999]] = None):
    if not interaction.guild:
        await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
        return

    removed = storage.remove_from_cart(interaction.guild.id, interaction.user.id, material, quantity)
    if not removed:
        await interaction.response.send_message(
            embed=discord.Embed(
                title="⚠️ הפריט לא בעגלה",
                description="החומר הזה לא נמצא כרגע בעגלה שלך.",
                color=discord.Color.red(),
            ),
            ephemeral=not guild_cart_public(storage, interaction.guild.id),
        )
        return

    await interaction.response.send_message(
        embed=discord.Embed(
            title="🔄 העגלה עודכנה",
            description="העגלה שלך עודכנה בהצלחה ✅",
            color=discord.Color.orange(),
        ),
        ephemeral=not guild_cart_public(storage, interaction.guild.id),
    )


@bot.tree.command(name="cart_view", description="הצגת העגלה והסכום הכולל")
@app_commands.describe(member="השאר ריק כדי לראות את העגלה שלך, או בחר משתמש אחר")
async def cart_view(interaction: discord.Interaction, member: Optional[discord.Member] = None):
    if not interaction.guild:
        await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
        return

    target = member or interaction.user
    embed = build_cart_embed(storage, interaction.guild, target)
    await interaction.response.send_message(embed=embed, ephemeral=not guild_cart_public(storage, interaction.guild.id))


@bot.tree.command(name="cart_clear", description="ניקוי העגלה")
@app_commands.describe(member="השאר ריק כדי לאפס את שלך. איפוס של משתמש אחר דורש אדמין")
async def cart_clear(interaction: discord.Interaction, member: Optional[discord.Member] = None):
    if not interaction.guild:
        await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
        return

    target = member or interaction.user

    if target.id != interaction.user.id:
        actor = interaction.user
        if not isinstance(actor, discord.Member) or not actor.guild_permissions.administrator:
            await interaction.response.send_message(
                embed=discord.Embed(
                    title="⛔ אין הרשאה",
                    description="רק אדמין יכול לאפס עגלה של משתמש אחר.",
                    color=discord.Color.red(),
                ),
                ephemeral=True,
            )
            return

    storage.clear_cart(interaction.guild.id, target.id)

    if target.id == interaction.user.id:
        title = "🧹 העגלה נוקתה"
        desc = "כל הפריטים הוסרו מהעגלה שלך."
    else:
        title = "🧹 עגלת משתמש נוקתה"
        desc = f"העגלה של {target.mention} אופסה בהצלחה."

    await interaction.response.send_message(
        embed=discord.Embed(
            title=title,
            description=desc,
            color=discord.Color.blurple(),
        ),
        ephemeral=not guild_cart_public(storage, interaction.guild.id),
    )


@bot.tree.command(name="checkout", description="הצגת סיכום קנייה")
async def checkout(interaction: discord.Interaction):
    if not interaction.guild:
        await interaction.response.send_message("הפקודה זמינה רק בתוך שרת.", ephemeral=True)
        return

    embed = build_cart_embed(storage, interaction.guild, interaction.user)
    embed.title = f"סיכום קנייה עבור {interaction.user.display_name}"
    embed.description = "כאן אפשר לבדוק את הפריטים והסכום הכולל לפני רכישה."
    await interaction.response.send_message(embed=embed)


def get_token() -> Optional[str]:
    token = os.getenv("DISCORD_TOKEN")
    if token:
        return token

    env_file = Path(".env")
    if env_file.exists():
        try:
            for line in env_file.read_text(encoding="utf-8").splitlines():
                if line.strip().startswith("DISCORD_TOKEN="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
        except OSError:
            return None

    return None


def main() -> None:
    token = get_token()
    if not token:
        raise RuntimeError(
            "DISCORD_TOKEN לא נמצא. יש להגדיר אותו במשתני סביבה או בקובץ .env."
        )
    bot.run(token)


if __name__ == "__main__":
    main()
