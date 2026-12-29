"""Config Flow / Options Flow for the zsh_bridge integration."""
from __future__ import annotations

import logging
import os
from collections import Counter
from copy import deepcopy
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entityfilter import FILTER_SCHEMA
from homeassistant.helpers.selector import (
    BooleanSelector,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.helpers.translation import async_get_translations

from . import discovery
from . import monitor
from . import validators as v
from .const import (
    CONF_DEVICES,
    CONF_GATEWAY_POLL_INTERVAL,
    CONF_GW_DEV,
    CONF_HOST,
    CONF_LOCAL_KEY,
    CONF_PASSWORD,
    CONF_TUYA_POLL_INTERVAL,
    CONF_USERNAME,
    DEFAULT_GATEWAY_POLL_INTERVAL,
    DEFAULT_TUYA_POLL_INTERVAL,
    DEVICE_TYPES,
    DOMAIN,
    GATEWAY_TIMEOUT,
    TYPE_LABELS,
    device_transport,
    merged_options,
)
from .gateway import Gateway, GatewayAuthError, GatewayConnectionError

_LOGGER = logging.getLogger(__name__)

_IMPORT_FILENAME = "zsh_bridge_import.yaml"

_CONN_ERROR_KEYS = ("invalid_host", "cannot_connect", "invalid_auth", "unknown")


def _password_selector() -> TextSelector:
    return TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


def _text_selector(multiline: bool = False) -> TextSelector:
    return TextSelector(TextSelectorConfig(multiline=multiline))


class _HomeKitSyncSelectSelector(SelectSelector):
    """SelectSelector that hands malformed input back to the step handler.

    HA validates selector values before calling the step; U-13 still needs
    the same form with errors.sync_entities=invalid_selection.
    """

    def __call__(self, data: Any) -> Any:
        try:
            return super().__call__(data)
        except vol.Invalid:
            return data


def _select(options: list[tuple[str, str]]) -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=[SelectOptionDict(value=value, label=label) for value, label in options],
            mode=SelectSelectorMode.DROPDOWN,
        )
    )



def _read_text_file(path: str) -> str:
    with open(path, encoding="utf-8") as fh:
        return fh.read()


_TYPE_SELECT = [
    (t, f"{TYPE_LABELS.get(t, t)}（{t}）") for t in DEVICE_TYPES
]
_TRANSPORT_SELECT = [("tuya", "Zigbee（cid + dp）"), ("knx", "KNX（module + 映射）")]


class ZshBridgeConfigFlow(ConfigFlow, domain=DOMAIN):
    """首次添加（手动 / 从 config.yaml 导入）、重新配置与重新验证。"""

    VERSION = 1

    def __init__(self) -> None:
        self._imported: dict | None = None
        self._gateway_data: dict | None = None
        self._tuya_data: dict | None = None

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    async def _async_close_gateway(self, gateway) -> None:
        session = getattr(gateway, "session", None)
        close = getattr(session, "close", None)
        if close is None:
            return
        try:
            await self.hass.async_add_executor_job(close)
        except Exception:  # noqa: BLE001
            _LOGGER.debug("关闭验证用 gateway session 失败", exc_info=True)

    async def _async_check_login(self, host: str, username: str, password: str) -> str | None:
        """Return None on success, else a translation key."""
        gateway = Gateway(host, username, password, timeout=GATEWAY_TIMEOUT)
        try:
            await self.hass.async_add_executor_job(gateway.login_checked)
        except GatewayAuthError:
            return "invalid_auth"
        except GatewayConnectionError:
            return "cannot_connect"
        except Exception:  # noqa: BLE001
            _LOGGER.exception("网关登录验证出现未知错误")
            return "unknown"
        finally:
            await self._async_close_gateway(gateway)
        return None

    def _imported_or(self, key, default):
        if self._imported is not None and key in self._imported:
            return self._imported[key]
        return default

    # ------------------------------------------------------------------
    # 首次配置
    # ------------------------------------------------------------------
    async def async_step_user(self, user_input: dict | None = None) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="user",
            menu_options=["manual", "import_yaml"],
        )

    async def async_step_manual(self, user_input: dict | None = None) -> ConfigFlowResult:
        return await self.async_step_gateway()

    async def async_step_import_yaml(self, user_input: dict | None = None) -> ConfigFlowResult:
        schema = vol.Schema(
            {
                vol.Optional("read_import_file", default=False): BooleanSelector(),
                vol.Optional("config_yaml", default=""): _text_selector(multiline=True),
            }
        )
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        if user_input is not None:
            read_file = bool(user_input.get("read_import_file"))
            text = str(user_input.get("config_yaml") or "")
            if read_file:
                path = self.hass.config.path(_IMPORT_FILENAME)
                try:
                    text = await self.hass.async_add_executor_job(_read_text_file, path)
                except OSError:
                    errors["base"] = "import_file_missing"
                    placeholders["detail"] = ""
            if not errors:
                try:
                    parsed = await self.hass.async_add_executor_job(v.parse_import_yaml, text)
                except v.ImportProblem as exc:
                    errors["base"] = exc.key
                    placeholders["detail"] = exc.detail
                else:
                    self._imported = parsed
                    return await self.async_step_import_summary()
            if errors:
                return self.async_show_form(
                    step_id="import_yaml",
                    data_schema=self.add_suggested_values_to_schema(schema, user_input),
                    errors=errors,
                    description_placeholders=placeholders,
                )
        return self.async_show_form(
            step_id="import_yaml",
            data_schema=schema,
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_import_summary(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return await self.async_step_gateway()
        parsed = self._imported or {}
        warnings = parsed.get("warnings") or []
        placeholders = {
            "summary": str(parsed.get("summary") or ""),
            "warnings": "\n".join(warnings),
        }
        return self.async_show_form(
            step_id="import_summary",
            data_schema=vol.Schema({}),
            description_placeholders=placeholders,
        )

    async def async_step_gateway(self, user_input: dict | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        default_host = ""
        if self._imported is not None:
            default_host = str(self._imported.get("host") or "")
        schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=default_host): _text_selector(),
                vol.Required(CONF_USERNAME, default="admin"): _text_selector(),
                vol.Optional(CONF_PASSWORD, default=""): _password_selector(),
            }
        )
        if user_input is not None:
            host_input = user_input.get(CONF_HOST)
            host, host_err = v.check_host(host_input)
            if host_err:
                errors[CONF_HOST] = "invalid_host"
            else:
                # unique_id / 去重 / 登录 / 存储统一用小写去空白后的 host
                host = host.lower()
            username = str(user_input.get(CONF_USERNAME) or "").strip()
            password = str(user_input.get(CONF_PASSWORD) or "")
            if not username:
                errors[CONF_USERNAME] = "username_required"
            if not password:
                errors[CONF_PASSWORD] = "password_required"
            if not errors:
                err = await self._async_check_login(host, username, password)
                if err:
                    errors["base"] = err
                else:
                    await self.async_set_unique_id(host)
                    self._abort_if_unique_id_configured()
                    self._gateway_data = {
                        CONF_HOST: host,
                        CONF_USERNAME: username,
                        CONF_PASSWORD: password,
                    }
                    return await self.async_step_tuya()
            return self.async_show_form(
                step_id="gateway",
                data_schema=self.add_suggested_values_to_schema(schema, user_input),
                errors=errors,
                description_placeholders=placeholders,
            )
        return self.async_show_form(
            step_id="gateway",
            data_schema=schema,
            description_placeholders=placeholders,
        )

    async def async_step_tuya(self, user_input: dict | None = None) -> ConfigFlowResult:
        imported_devices = (self._imported or {}).get("devices") or []
        has_zigbee = any("cid" in d for d in imported_devices)
        schema = vol.Schema(
            {
                vol.Required("tuya_enabled", default=has_zigbee): BooleanSelector(),
                vol.Optional(CONF_GW_DEV, default=""): _text_selector(),
                vol.Optional(CONF_LOCAL_KEY, default=""): _password_selector(),
            }
        )
        errors: dict[str, str] = {}
        if user_input is not None:
            enabled = bool(user_input.get("tuya_enabled"))
            gw_dev = str(user_input.get(CONF_GW_DEV) or "").strip()
            local_key = str(user_input.get(CONF_LOCAL_KEY) or "").strip()
            if enabled:
                if not gw_dev:
                    errors[CONF_GW_DEV] = "gw_dev_required"
                if not local_key:
                    errors[CONF_LOCAL_KEY] = "local_key_required"
            if errors:
                return self.async_show_form(
                    step_id="tuya",
                    data_schema=self.add_suggested_values_to_schema(schema, user_input),
                    errors=errors,
                )
            self._tuya_data = {
                CONF_GW_DEV: gw_dev if enabled else "",
                CONF_LOCAL_KEY: local_key if enabled else "",
                "tuya_enabled": enabled,
            }
            return await self.async_step_confirm()
        return self.async_show_form(step_id="tuya", data_schema=schema)

    def _confirm_placeholders(self) -> dict[str, str]:
        gateway_data = self._gateway_data or {}
        tuya_data = self._tuya_data or {}
        devices = (self._imported or {}).get("devices") or []
        knx_n = sum(1 for d in devices if "knx" in d)
        tuya_n = len(devices) - knx_n
        host = gateway_data.get(CONF_HOST, "")
        if tuya_data.get("tuya_enabled"):
            gw_dev = str(tuya_data.get(CONF_GW_DEV) or "")
            zigbee = f"已启用（gw_dev …{gw_dev[-4:]}）"
        else:
            zigbee = "未启用"
        if devices:
            device_line = f"设备：{len(devices)} 台（KNX {knx_n} · Zigbee {tuya_n}）"
        else:
            device_line = "设备表为空：完成后到 集成 → 配置 → 设备表 添加设备。"
        return {
            "gateway": f"网关：{host} · 登录验证通过",
            "zigbee": f"Zigbee 局域网：{zigbee}",
            "devices": device_line,
        }

    async def async_step_confirm(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            gateway_data = self._gateway_data or {}
            tuya_data = self._tuya_data or {}
            host = gateway_data[CONF_HOST]
            data = {
                CONF_HOST: host,
                CONF_USERNAME: gateway_data[CONF_USERNAME],
                CONF_PASSWORD: gateway_data[CONF_PASSWORD],
                CONF_GW_DEV: tuya_data.get(CONF_GW_DEV, ""),
                CONF_LOCAL_KEY: tuya_data.get(CONF_LOCAL_KEY, ""),
            }
            options = {
                CONF_GATEWAY_POLL_INTERVAL: self._imported_or(
                    "gateway_poll_interval", DEFAULT_GATEWAY_POLL_INTERVAL
                ),
                CONF_TUYA_POLL_INTERVAL: self._imported_or(
                    "tuya_poll_interval", DEFAULT_TUYA_POLL_INTERVAL
                ),
                CONF_DEVICES: list((self._imported or {}).get("devices") or []),
            }
            return self.async_create_entry(
                title=f"智好生活桥 ({host})", data=data, options=options
            )
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({}),
            description_placeholders=self._confirm_placeholders(),
        )

    # ------------------------------------------------------------------
    # reconfigure（host 只读：unique_id = host）
    # ------------------------------------------------------------------
    async def async_step_reconfigure(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        data = dict(entry.data)
        host = str(data.get(CONF_HOST) or "").strip().lower()
        errors: dict[str, str] = {}
        schema = vol.Schema(
            {
                vol.Optional(CONF_USERNAME, default=data.get(CONF_USERNAME, "")): _text_selector(),
                vol.Optional(CONF_PASSWORD): _password_selector(),
                vol.Optional(CONF_GW_DEV, default=data.get(CONF_GW_DEV, "")): _text_selector(),
                vol.Optional(CONF_LOCAL_KEY): _password_selector(),
            }
        )
        placeholders = {"host": host, "username": data.get(CONF_USERNAME, "")}
        if user_input is not None:
            new = dict(data)
            new[CONF_HOST] = host
            username = str(user_input.get(CONF_USERNAME) or "").strip()
            if username:
                new[CONF_USERNAME] = username
            password = str(user_input.get(CONF_PASSWORD) or "")
            if password:
                new[CONF_PASSWORD] = password
            gw_dev = str(user_input.get(CONF_GW_DEV) or "").strip()
            if gw_dev:
                new[CONF_GW_DEV] = gw_dev
            local_key = str(user_input.get(CONF_LOCAL_KEY) or "").strip()
            if local_key:
                new[CONF_LOCAL_KEY] = local_key

            err = await self._async_check_login(
                host, new.get(CONF_USERNAME, ""), new.get(CONF_PASSWORD, "")
            )
            if err:
                errors["base"] = err
                return self.async_show_form(
                    step_id="reconfigure",
                    data_schema=self.add_suggested_values_to_schema(schema, user_input),
                    errors=errors,
                    description_placeholders=placeholders,
                )
            return self.async_update_reload_and_abort(entry, data=new)

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=schema,
            description_placeholders=placeholders,
        )

    # ------------------------------------------------------------------
    # reauth（只问密码）
    # ------------------------------------------------------------------
    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        data = dict(entry.data)
        placeholders = {"username": data.get(CONF_USERNAME, "")}
        schema = vol.Schema({vol.Required(CONF_PASSWORD): _password_selector()})
        errors: dict[str, str] = {}
        if user_input is not None:
            password = str(user_input.get(CONF_PASSWORD) or "")
            err = await self._async_check_login(
                data.get(CONF_HOST, ""), data.get(CONF_USERNAME, ""), password
            )
            if err:
                errors["base"] = err
            else:
                new = dict(data)
                new[CONF_PASSWORD] = password
                return self.async_update_reload_and_abort(entry, data=new)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=schema,
            errors=errors,
            description_placeholders=placeholders,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> "ZshBridgeOptionsFlow":
        return ZshBridgeOptionsFlow()


# ---------------------------------------------------------------------------
# Options flow
# ---------------------------------------------------------------------------
_DEVICE_CHOICE = "device_choice"
_NEW_DEVICE = "__new__"
_DELETE_DEVICE = "delete_device"


class ZshBridgeOptionsFlow(OptionsFlowWithReload):
    """菜单式 Options：轮询参数 / 设备表 / YAML 导入导出。"""

    def __init__(self) -> None:
        self._edit_aid: str | None = None
        self._view_transport: str | None = None
        self._draft_name: str | None = None
        self._draft_type: str | None = None
        self._pending_switch: dict | None = None
        self._pending_yaml: dict | None = None
        # 扫描网关设备（docs/design-discovery.md）
        self._scan_task = None
        self._scan_outcome = None
        self._scan_error: str | None = None
        # 实时监测（docs/design-monitor.md + docs/design-monitor-fast.md）
        self._monitor_task = None
        self._monitor_outcome = None
        self._monitor_error: str | None = None
        # 选的监测时长只存 flow 内存（不写 options）；首次默认 20 秒
        self._monitor_window_s = int(monitor.MONITOR_DEFAULT_WINDOW_S)
        # HomeKit 同步清单的失败/多桥状态（docs/design-homekit-sync.md）
        self._homekit_sync_error_text: str | None = None
        self._homekit_sync_titles: str = ""

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def _options(self) -> dict:
        return merged_options(self.config_entry)

    def _devices(self) -> list[dict]:
        return list(self._options().get(CONF_DEVICES) or [])

    def _device(self, aid: str | None) -> dict | None:
        if not aid:
            return None
        for dev in self._devices():
            if dev.get("aid") == aid:
                return dev
        return None

    def _save_devices(self, devices: list[dict]) -> ConfigFlowResult:
        options = self._options()
        options[CONF_DEVICES] = devices
        return self.async_create_entry(title="", data=options)

    # ------------------------------------------------------------------
    # HomeKit 同步清单（docs/design-homekit-sync.md）
    # ------------------------------------------------------------------
    _HOMEKIT_DOMAIN_ORDER = {"light": 0, "climate": 1, "cover": 2, "fan": 3}
    _HOMEKIT_FILTER_LIST_KEYS = (
        "include_domains",
        "include_entities",
        "include_entity_globs",
        "exclude_domains",
        "exclude_entities",
        "exclude_entity_globs",
    )

    def _homekit_zsh_entries(self) -> list:
        ent_reg = er.async_get(self.hass)
        return [
            e
            for e in er.async_entries_for_config_entry(
                ent_reg, self.config_entry.entry_id
            )
            if getattr(e, "platform", None) == DOMAIN
        ]

    @staticmethod
    def _homekit_mode(entry) -> str:
        options = getattr(entry, "options", None) or {}
        data = getattr(entry, "data", None) or {}
        return str(options.get("mode") or data.get("mode") or "bridge")

    @classmethod
    def _homekit_checked_filter(cls, raw: Any) -> dict:
        """Missing filter → {}; present list keys must be real lists (U-27)."""
        if raw is None:
            return {}
        if not isinstance(raw, dict):
            raise ValueError("filter 不是对象")
        for key in cls._HOMEKIT_FILTER_LIST_KEYS:
            if key in raw and not isinstance(raw[key], list):
                raise ValueError(f"filter.{key} 必须是 list")
        return dict(raw)

    @classmethod
    def _homekit_filter_convert(cls, raw: Any):
        return FILTER_SCHEMA(cls._homekit_checked_filter(raw))

    @classmethod
    def _homekit_raw_filter(cls, hk) -> dict:
        raw = (getattr(hk, "options", None) or {}).get("filter")
        return cls._homekit_checked_filter(raw)

    def _homekit_bridge(self, zsh_entries):
        """Return (bridge, error_code, titles); never hard-code an entry id."""
        entries = [
            e
            for e in self.hass.config_entries.async_entries("homekit")
            if self._homekit_mode(e) == "bridge"
        ]
        if not entries:
            return None, "missing", []
        if len(entries) == 1:
            return entries[0], None, []
        ids = [e.entity_id for e in zsh_entries]
        matched = []
        for hk in entries:
            try:
                ef = self._homekit_filter_convert(
                    (getattr(hk, "options", None) or {}).get("filter")
                )
            except Exception:  # noqa: BLE001
                continue
            if any(ef(eid) for eid in ids):
                matched.append(hk)
        if len(matched) == 1:
            return matched[0], None, []
        return None, "multiple", [e.title for e in entries]

    def _show_homekit_sync_error(self, text: str) -> ConfigFlowResult:
        self._homekit_sync_error_text = text or "未知错误"
        return self.async_show_menu(
            step_id="homekit_sync_error",
            menu_options=["init"],
            description_placeholders={"error": self._homekit_sync_error_text},
        )

    def _homekit_area_name(self, ent) -> str:
        area_id = ent.area_id
        if not area_id and ent.device_id:
            dev = dr.async_get(self.hass).async_get(ent.device_id)
            if dev is not None:
                area_id = dev.area_id
        if not area_id:
            return ""
        area = ar.async_get(self.hass).async_get_area(area_id)
        return area.name if area is not None else ""

    def _homekit_entity_name(self, ent) -> str:
        if ent.name:
            return ent.name
        state = self.hass.states.get(ent.entity_id)
        if state is not None and getattr(state, "name", None):
            return state.name
        return ent.entity_id

    def _homekit_closed_hidden(self, ent, ef) -> bool:
        """HomeKit skips hidden/entity_category unless explicitly included."""
        if ent.entity_category is None and ent.hidden_by is None:
            return False
        return not ef.explicitly_included(ent.entity_id)

    def _homekit_snapshot(self, zsh_entries, ef) -> dict:
        rows = []
        for ent in zsh_entries:
            eid = ent.entity_id
            state = self.hass.states.get(eid)
            in_now = (
                ent.disabled_by is None
                and state is not None
                and bool(ef(eid))
                and not self._homekit_closed_hidden(ent, ef)
            )
            rows.append(
                {
                    "ent": ent,
                    "name": self._homekit_entity_name(ent),
                    "area": self._homekit_area_name(ent),
                    "in_now": in_now,
                }
            )
        rows.sort(
            key=lambda r: (
                self._HOMEKIT_DOMAIN_ORDER.get(r["ent"].domain, 99),
                r["area"],
                r["name"],
                r["ent"].entity_id,
            )
        )
        selectable = [r for r in rows if r["ent"].disabled_by is None]
        return {
            "rows": rows,
            "by_id": {r["ent"].entity_id: r["ent"] for r in rows},
            "selectable": selectable,
            "total": len(rows),
            "disabled": sum(1 for r in rows if r["ent"].disabled_by is not None),
            "hidden": sum(1 for r in rows if r["ent"].hidden_by is not None),
            "selectable_count": len(selectable),
            "synced": sum(1 for r in selectable if r["in_now"]),
        }

    async def _homekit_sync_labels(self, snap, ef, raw_filter) -> dict[str, str]:
        lang = str(getattr(self.hass.config, "language", "") or "en")
        zh = lang.lower().startswith("zh")
        hidden_tag = "（已隐藏）" if zh else "(hidden)"
        missing_tag = "（域未包含）" if zh else "(domain not included)"
        try:
            tr = await async_get_translations(self.hass, lang, "options", {DOMAIN})
            prefix = f"component.{DOMAIN}.options.step.homekit_sync."
            hidden_tag = tr.get(prefix + "hidden_tag") or hidden_tag
            missing_tag = tr.get(prefix + "domain_missing_tag") or missing_tag
        except Exception:  # noqa: BLE001 - label fallback must not break the form
            _LOGGER.debug("读取 HomeKit 同步标签翻译失败", exc_info=True)
        include_domains = raw_filter.get("include_domains") or []
        labels: dict[str, str] = {}
        for row in snap["rows"]:
            ent = row["ent"]
            eid = ent.entity_id
            label = f"{ent.domain} · {row['name']} · {eid}"
            if ent.hidden_by is not None:
                label = f"{label} {hidden_tag}"
            domain_missing = (
                bool(include_domains)
                and ent.domain not in include_domains
                and not ef.explicitly_included(eid)
            )
            if domain_missing:
                label = f"{label} {missing_tag}"
            labels[eid] = label
        return labels

    def _homekit_sync_placeholders(self, hk, snap) -> dict[str, str]:
        lang = str(getattr(self.hass.config, "language", "") or "en")
        sep = "、" if lang.lower().startswith("zh") else ", "
        disabled_names = [
            r["name"] for r in snap["rows"] if r["ent"].disabled_by is not None
        ]
        disabled_list = sep.join(disabled_names)
        if not disabled_list:
            disabled_list = "（无）" if lang.lower().startswith("zh") else "(none)"
        return {
            "hk_title": str(hk.title or ""),
            "total": str(snap["total"]),
            "synced": str(snap["synced"]),
            "disabled": str(snap["disabled"]),
            "hidden": str(snap["hidden"]),
            "selectable": str(snap["selectable_count"]),
            "disabled_list": disabled_list,
        }

    def _homekit_sync_schema(self, snap, labels, default_ids) -> vol.Schema:
        options = [
            SelectOptionDict(
                value=r["ent"].entity_id, label=labels[r["ent"].entity_id]
            )
            for r in snap["selectable"]
        ]
        return vol.Schema(
            {
                vol.Required(
                    "sync_entities", default=list(default_ids)
                ): _HomeKitSyncSelectSelector(
                    SelectSelectorConfig(
                        options=options,
                        mode=SelectSelectorMode.LIST,
                        multiple=True,
                        sort=False,
                        custom_value=True,
                    )
                ),
                vol.Optional("select_all", default=False): BooleanSelector(),
            }
        )

    def _homekit_target_filter(self, raw_filter, snap, wanted) -> dict:
        """Change only zsh selectable ids in include/exclude_entities."""
        f = deepcopy(raw_filter)
        sel = {r["ent"].entity_id for r in snap["selectable"]}
        for key in ("include_entities", "exclude_entities"):
            if key in f:
                f[key] = [x for x in f[key] if x not in sel]
        ef = FILTER_SCHEMA(dict(f))
        add_include: list[str] = []
        add_exclude: list[str] = []
        for eid in sorted(sel):
            ent = snap["by_id"][eid]
            base_in = bool(ef(eid)) and not self._homekit_closed_hidden(ent, ef)
            if eid in wanted:
                if not base_in:
                    add_include.append(eid)
            elif bool(ef(eid)):
                add_exclude.append(eid)
        if add_include:
            f["include_entities"] = list(f.get("include_entities") or []) + add_include
        if add_exclude:
            f["exclude_entities"] = list(f.get("exclude_entities") or []) + add_exclude
        final = FILTER_SCHEMA(dict(f))
        for eid in sel:
            ent = snap["by_id"][eid]
            effective = bool(final(eid)) and not self._homekit_closed_hidden(ent, final)
            if effective != (eid in wanted):
                raise ValueError(f"HomeKit filter 校验失败：{eid}")
        return f

    async def async_step_homekit_sync(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        zsh_entries = self._homekit_zsh_entries()
        hk, bridge_error, titles = self._homekit_bridge(zsh_entries)
        if bridge_error == "missing":
            return await self.async_step_homekit_sync_missing()
        if bridge_error == "multiple":
            sep = "、" if str(self.hass.config.language).lower().startswith("zh") else ", "
            self._homekit_sync_titles = sep.join(str(t or "") for t in titles)
            return await self.async_step_homekit_sync_multiple()
        if hk is None:
            return self._show_homekit_sync_error("未找到 HomeKit 桥")
        if getattr(hk, "state", None) is not ConfigEntryState.LOADED:
            return self._show_homekit_sync_error(f"HomeKit 桥「{hk.title}」未加载")
        try:
            raw_filter = self._homekit_raw_filter(hk)
            ef = self._homekit_filter_convert(raw_filter)
        except Exception as exc:  # noqa: BLE001
            return self._show_homekit_sync_error(f"HomeKit filter 无效：{exc}")

        snap = self._homekit_snapshot(zsh_entries, ef)
        labels = await self._homekit_sync_labels(snap, ef, raw_filter)
        placeholders = self._homekit_sync_placeholders(hk, snap)
        default_ids = [
            r["ent"].entity_id for r in snap["selectable"] if r["in_now"]
        ]
        selectable_ids = {r["ent"].entity_id for r in snap["selectable"]}

        if user_input is None:
            return self.async_show_form(
                step_id="homekit_sync",
                data_schema=self._homekit_sync_schema(snap, labels, default_ids),
                description_placeholders=placeholders,
            )

        select_all = bool(user_input.get("select_all"))
        if select_all:
            wanted = set(selectable_ids)
        else:
            raw_sync = user_input.get("sync_entities", [])
            if not isinstance(raw_sync, (list, tuple, set)):
                invalid = True
            else:
                invalid = any(
                    not isinstance(x, str) or x not in selectable_ids for x in raw_sync
                )
            if invalid:
                schema = self._homekit_sync_schema(snap, labels, default_ids)
                schema = self.add_suggested_values_to_schema(schema, user_input)
                return self.async_show_form(
                    step_id="homekit_sync",
                    data_schema=schema,
                    errors={"sync_entities": "invalid_selection"},
                    description_placeholders=placeholders,
                )
            wanted = {str(x) for x in raw_sync}

        try:
            new_filter = self._homekit_target_filter(raw_filter, snap, wanted)
            new_options = dict(getattr(hk, "options", None) or {})
            if new_filter != raw_filter:
                new_options["filter"] = new_filter
                self.hass.config_entries.async_update_entry(hk, options=new_options)
        except Exception as exc:  # noqa: BLE001
            _LOGGER.exception("更新 HomeKit filter 失败")
            return self._show_homekit_sync_error(str(exc) or "未知错误")
        return self.async_create_entry(title="", data=self._options())

    async def async_step_homekit_sync_missing(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="homekit_sync_missing", menu_options=["init"]
        )

    async def async_step_homekit_sync_multiple(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="homekit_sync_multiple",
            menu_options=["init"],
            description_placeholders={"titles": self._homekit_sync_titles},
        )

    async def async_step_homekit_sync_error(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="homekit_sync_error",
            menu_options=["init"],
            description_placeholders={
                "error": self._homekit_sync_error_text or "未知错误"
            },
        )

    # ------------------------------------------------------------------
    # 首页菜单
    # ------------------------------------------------------------------
    async def async_step_init(self, user_input: dict | None = None) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="init",
            menu_options=[
                "params",
                "devices",
                "scan",
                "monitor",
                "homekit_sync",
                "yaml",
                "close",
            ],
        )

    async def async_step_close(self, user_input: dict | None = None) -> ConfigFlowResult:
        return self.async_create_entry(title="", data=self._options())

    # ------------------------------------------------------------------
    # 扫描网关 Zigbee 设备（docs/design-discovery.md）
    # ------------------------------------------------------------------
    def _scan_runtime(self):
        return getattr(self.config_entry, "runtime_data", None)

    @staticmethod
    def _attempts_suffix(attempts) -> str:
        n = int(attempts or 0)
        return f"（已重试 {n} 次）" if n else "（预算用尽，未发起）"

    @staticmethod
    def _scan_issues(outcome) -> str:
        lines: list[str] = []
        if not outcome.load_ok:
            lines.append(
                "⚠ loadModules 读取失败：{}{}。"
                "本次只用 subdev_query 在线列表 ∪ 已配置 cid 扫描，"
                "可能漏掉不在在线列表里的面板与开合帘电机。".format(
                    outcome.load_error or discovery.LOAD_DEFAULT_ERROR,
                    ZshBridgeOptionsFlow._attempts_suffix(outcome.load_attempts),
                )
            )
        if not outcome.subdev_ok:
            lines.append(
                "⚠ 在线设备列表读取失败：{}{}。"
                "本次只用 loadModules Zigbee 名单 ∪ 已配置 cid 扫描。".format(
                    outcome.subdev_error or discovery.SUBDEV_DEFAULT_ERROR,
                    ZshBridgeOptionsFlow._attempts_suffix(outcome.subdev_attempts),
                )
            )
        if outcome.load_unparsed:
            lines.append(
                "loadModules 有 {} 条 Zigbee 条目无法解析 cid（已忽略）：{}。".format(
                    len(outcome.load_unparsed), "、".join(outcome.load_unparsed)
                )
            )
        for cid in outcome.curtain_no_dp1:
            lines.append(f"开合帘电机 {cid} 的 dps 里没有 dp1，未列为候选。")
        failed = sorted(
            cid for cid, err in outcome.failed.items() if err != discovery.SCAN_TIMEOUT
        )
        timed = sorted(
            cid for cid, err in outcome.failed.items() if err == discovery.SCAN_TIMEOUT
        )
        if failed:
            lines.append(f"dps 读取失败 {len(failed)} 个 cid：{'、'.join(failed)}。")
        if timed:
            lines.append(
                f"扫描超时 {len(timed)} 个 cid：{'、'.join(timed)}（未读取，重新扫描再试）。"
            )
        return "\n".join(lines)

    @staticmethod
    def _scan_added_list_text(added: list[dict]) -> str:
        if not added:
            return "无"
        return "\n".join(
            "- {} → {}（{}）".format(
                discovery.candidate_label(ch),
                ch.get("name", ""),
                ch.get("aid", ""),
            )
            for ch in added
        )

    def _scan_result_placeholders(self, outcome, summary: dict) -> dict:
        return {
            "load_zigbee": str(outcome.load_zigbee),
            "online": str(len(outcome.online_cids)),
            "cids": str(len(outcome.cids)),
            "configured": str(len(outcome.configured_cids)),
            "light_total": str(summary["light_total"]),
            "light_addable": str(summary["light_addable"]),
            "light_added": str(summary["light_added"]),
            "curtain_total": str(summary["curtain_total"]),
            "curtain_addable": str(summary["curtain_addable"]),
            "curtain_added": str(summary["curtain_added"]),
            "addable": str(len(summary["addable"])),
            "added": str(len(summary["added"])),
            "issues": self._scan_issues(outcome),
        }

    def _scan_select_placeholders(self, outcome, summary: dict) -> dict:
        return {
            "light_addable": str(summary["light_addable"]),
            "curtain_addable": str(summary["curtain_addable"]),
            "added": str(len(summary["added"])),
            "issues": self._scan_issues(outcome),
            "added_list": self._scan_added_list_text(summary["added"]),
        }

    def _show_scan_error(self, error_text: str) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="scan_error",
            menu_options=["scan", "init"],
            description_placeholders={"error": error_text or "未知错误"},
        )

    @staticmethod
    def _scan_source_error(outcome) -> str:
        parts: list[str] = []
        if not outcome.load_ok:
            parts.append(
                "loadModules: {}{}".format(
                    outcome.load_error or discovery.LOAD_DEFAULT_ERROR,
                    ZshBridgeOptionsFlow._attempts_suffix(outcome.load_attempts),
                )
            )
        if not outcome.subdev_ok:
            parts.append(
                "subdev_query: {}{}".format(
                    outcome.subdev_error or discovery.SUBDEV_DEFAULT_ERROR,
                    ZshBridgeOptionsFlow._attempts_suffix(outcome.subdev_attempts),
                )
            )
        return "；".join(parts) or "未知错误"

    async def _async_run_scan(self, runtime, devices: list[dict]) -> None:
        try:
            knx = getattr(runtime, "knx", None)
            lock = getattr(knx, "_io_lock", None) if knx is not None else None
            self._scan_outcome = await discovery.async_scan(
                self.hass, runtime.tuya, runtime.gateway, devices, lock=lock
            )
            self._scan_error = None
        except Exception as err:  # noqa: BLE001
            _LOGGER.exception("扫描网关 Zigbee 子设备失败")
            self._scan_outcome = None
            self._scan_error = str(err) or "未知错误"
        finally:
            runtime.scan_in_progress = False

    async def async_step_scan(self, user_input: dict | None = None) -> ConfigFlowResult:
        """Options → 扫描网关设备（progress task + 重试；见 docs/design-scan2.md）。"""
        runtime = self._scan_runtime()
        if runtime is None or getattr(runtime, "tuya", None) is None:
            return self.async_show_menu(step_id="scan_no_tuya", menu_options=["init"])

        if self._scan_task is None:
            if getattr(runtime, "scan_in_progress", False):
                return self.async_show_menu(
                    step_id="scan_busy", menu_options=["scan", "init"]
                )
            runtime.scan_in_progress = True
            self._scan_outcome = None
            self._scan_error = None
            devices = self._devices()
            self._scan_task = self.hass.async_create_task(
                self._async_run_scan(runtime, devices)
            )
            return self.async_show_progress(
                step_id="scan",
                progress_action="scanning",
                progress_task=self._scan_task,
            )

        if not self._scan_task.done():
            return self.async_show_progress(
                step_id="scan",
                progress_action="scanning",
                progress_task=self._scan_task,
            )

        task = self._scan_task
        self._scan_task = None
        try:
            task.result()
        except Exception as err:  # noqa: BLE001 - cancelled / unexpected
            self._scan_outcome = None
            self._scan_error = str(err) or "未知错误"
        return self.async_show_progress_done(next_step_id="scan_result")

    async def async_step_scan_result(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        outcome = self._scan_outcome
        if outcome is None:
            return self._show_scan_error(self._scan_error or "未知错误")

        summary = discovery.summarize(outcome.candidates, self._devices())
        if summary["addable"]:
            return self.async_show_menu(
                step_id="scan_result",
                menu_options=["scan_select", "scan", "init"],
                description_placeholders=self._scan_result_placeholders(
                    outcome, summary
                ),
            )
        if outcome.candidates:
            return self.async_show_menu(
                step_id="scan_all_added",
                menu_options=["scan", "init"],
                description_placeholders={
                    "light_total": str(summary["light_total"]),
                    "curtain_total": str(summary["curtain_total"]),
                    "added": str(len(summary["added"])),
                    "issues": self._scan_issues(outcome),
                },
            )
        if not outcome.load_ok or not outcome.subdev_ok:
            return self._show_scan_error(self._scan_source_error(outcome))
        return self.async_show_menu(
            step_id="scan_empty",
            menu_options=["scan", "init"],
            description_placeholders={
                "cids": str(len(outcome.cids)),
                "issues": self._scan_issues(outcome),
            },
        )

    # 这些 step_id 是 async_show_menu 的落点：HA 要求存在同名 async_step_<id> 方法。
    async def async_step_scan_busy(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(step_id="scan_busy", menu_options=["scan", "init"])

    async def async_step_scan_no_tuya(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(step_id="scan_no_tuya", menu_options=["init"])

    async def async_step_scan_empty(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        return await self.async_step_scan_result()

    async def async_step_scan_all_added(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        return await self.async_step_scan_result()

    async def async_step_scan_error(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        return await self.async_step_scan_result()

    def _scan_select_form(
        self,
        outcome,
        summary: dict,
        errors: dict | None = None,
    ) -> ConfigFlowResult:
        options = [
            SelectOptionDict(
                value=discovery.channel_value(ch),
                label=discovery.candidate_label(ch),
            )
            for ch in summary["addable"]
        ]
        schema = vol.Schema(
            {
                vol.Optional("channels"): SelectSelector(
                    SelectSelectorConfig(
                        options=options,
                        multiple=True,
                        mode=SelectSelectorMode.LIST,
                        sort=False,
                        # 允许任意字符串过 schema，由提交步骤校验 → errors.invalid_selection
                        custom_value=True,
                    )
                ),
                vol.Optional("select_all", default=False): BooleanSelector(),
            }
        )
        return self.async_show_form(
            step_id="scan_select",
            data_schema=schema,
            errors=errors or {},
            description_placeholders=self._scan_select_placeholders(outcome, summary),
        )

    def _build_scan_devices(
        self, chosen: list[dict], devices: list[dict]
    ) -> list[dict] | None:
        used_aids = {str(d.get("aid") or "").lower() for d in devices}
        used_names = {str(d.get("name") or "").lower() for d in devices}
        new_devices: list[dict] = []
        for cand in chosen:
            kind = cand.get("kind") or "light"
            cid = str(cand["cid"])
            dp = str(cand["dp"])
            tl = cand.get("type_label")
            if kind == "curtain":
                aid = discovery.make_aid(cid, dp, used_aids, kind="curtain")
                name = discovery.make_default_name(
                    cid, dp, used_names, type_label=tl, kind="curtain"
                )
                raw = {
                    "aid": aid,
                    "name": name,
                    "type": "curtain",
                    "cid": cid,
                    "dp": "1",
                    "state_dp": "1",
                }
            else:
                aid = discovery.make_aid(cid, dp, used_aids, kind="light")
                name = discovery.make_default_name(
                    cid, dp, used_names, type_label=tl, kind="light"
                )
                raw = {
                    "aid": aid,
                    "name": name,
                    "type": "light",
                    "cid": cid,
                    "dp": dp,
                    "state_dp": dp,
                }
            normalized, problems = v.normalize_device(raw, None)
            if problems:
                return None
            new_devices.append(normalized)
        return new_devices

    async def async_step_scan_select(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        outcome = self._scan_outcome
        if outcome is None:
            return await self.async_step_scan_result()

        devices = self._devices()
        summary = discovery.summarize(outcome.candidates, devices)

        if user_input is None:
            return self._scan_select_form(outcome, summary)

        # 全选：取自扫描时的 addable（提交前还会过 stale 检查）
        if bool(user_input.get("select_all")):
            chosen = [dict(c) for c in outcome.addable]
        else:
            raw = user_input.get("channels") or []
            if isinstance(raw, str):
                raw = [raw]
            by_key = {(c["cid"], c["dp"]): c for c in outcome.candidates}
            chosen = []
            for value in raw:
                parsed = discovery.parse_channel_value(value)
                cand = by_key.get(parsed) if parsed is not None else None
                if cand is None:
                    return self._scan_select_form(
                        outcome, summary, errors={"base": "invalid_selection"}
                    )
                chosen.append(dict(cand))

        if not chosen:
            return self._scan_select_form(
                outcome, summary, errors={"base": "no_selection"}
            )

        # 去重并排序：light 前（cid, int(dp)），curtain 后（cid）
        uniq: dict[tuple[str, str], dict] = {}
        for cand in chosen:
            uniq[(cand["cid"], cand["dp"])] = cand
        chosen = sorted(
            uniq.values(),
            key=lambda c: (
                0 if c["kind"] == "light" else 1,
                c["cid"],
                int(c["dp"]),
            ),
        )

        # 提交前重读设备表：任何已添加 → stale_selection（刷新列表后重确认）
        if any(
            discovery.is_added(devices, c["cid"], c["dp"], c["kind"])
            for c in chosen
        ):
            summary = discovery.summarize(outcome.candidates, devices)
            return self._scan_select_form(
                outcome, summary, errors={"base": "stale_selection"}
            )

        new_devices = self._build_scan_devices(chosen, devices)
        if new_devices is None:
            return self._scan_select_form(
                outcome, summary, errors={"base": "invalid_selection"}
            )

        options = self._options()
        options[CONF_DEVICES] = list(devices) + new_devices
        counts = Counter(d.get("cid") for d in options[CONF_DEVICES] if d.get("cid"))
        for cid, n in counts.items():
            if n > 1:
                _LOGGER.warning(
                    "同一 cid 已被 %d 个 aid 使用，确认是否多回路。cid=%s", n, cid
                )
        return self.async_create_entry(title="", data=options)

    # ------------------------------------------------------------------
    # 实时监测（docs/design-monitor.md）
    # ------------------------------------------------------------------
    def _monitor_channels(self):
        return monitor.channels_from_devices(self._devices())

    def _monitor_count_placeholders(self, channels) -> dict[str, str]:
        return {
            "channels": str(len(channels)),
            "light_channels": str(sum(1 for c in channels if c.kind == "light")),
            "curtain_channels": str(sum(1 for c in channels if c.kind == "curtain")),
        }

    async def async_step_monitor(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        """Describe the monitor: counts + how-to; no task started here."""
        runtime = self._scan_runtime()
        if runtime is None or getattr(runtime, "tuya", None) is None:
            return self.async_show_menu(step_id="monitor_no_tuya", menu_options=["init"])
        if getattr(runtime, "scan_in_progress", False):
            return self.async_show_menu(
                step_id="monitor_busy", menu_options=["monitor_duration", "init"]
            )
        channels = self._monitor_channels()
        if not channels:
            return self.async_show_menu(
                step_id="monitor_no_channels", menu_options=["init"]
            )
        return self.async_show_menu(
            step_id="monitor",
            menu_options=["monitor_duration", "init"],
            description_placeholders=self._monitor_count_placeholders(channels),
        )

    def _monitor_duration_schema(self) -> vol.Schema:
        window = int(self._monitor_window_s)
        schema = vol.Schema(
            {
                vol.Required("duration", default=str(window)): SelectSelector(
                    SelectSelectorConfig(
                        options=[
                            SelectOptionDict(value=str(v), label=f"{v} 秒")
                            for v in monitor.MONITOR_WINDOW_OPTIONS
                        ],
                        mode=SelectSelectorMode.DROPDOWN,
                        # 让任意字符串过 schema → 由 handler 校验并回
                        # errors.duration="invalid_duration"（U-69 可达）
                        custom_value=True,
                    )
                )
            }
        )
        return self.add_suggested_values_to_schema(
            schema, {"duration": str(window)}
        )

    async def async_step_monitor_duration(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        """Choose the monitor window (10/20/30/60 s, default/last = flow state)."""
        runtime = self._scan_runtime()
        if runtime is None or getattr(runtime, "tuya", None) is None:
            return self.async_show_menu(step_id="monitor_no_tuya", menu_options=["init"])
        if getattr(runtime, "scan_in_progress", False):
            return self.async_show_menu(
                step_id="monitor_busy", menu_options=["monitor_duration", "init"]
            )
        if not self._monitor_channels():
            return self.async_show_menu(
                step_id="monitor_no_channels", menu_options=["init"]
            )

        errors: dict[str, str] = {}
        if user_input is not None:
            raw = str(user_input.get("duration") or "").strip()
            try:
                value = int(raw)
            except (TypeError, ValueError):
                value = None
            if value in monitor.MONITOR_WINDOW_OPTIONS:
                self._monitor_window_s = value
                return await self.async_step_monitor_start()
            errors["duration"] = "invalid_duration"
        return self.async_show_form(
            step_id="monitor_duration",
            data_schema=self._monitor_duration_schema(),
            errors=errors,
        )

    async def _async_run_monitor(
        self, runtime, devices: list[dict], window_s: int
    ) -> None:
        try:
            tuya_coord = getattr(runtime, "tuya_coord", None)
            tuya_lock = (
                getattr(tuya_coord, "_io_lock", None)
                if tuya_coord is not None
                else None
            )
            knx = getattr(runtime, "knx", None)
            knx_lock = getattr(knx, "_io_lock", None) if knx is not None else None
            self._monitor_outcome = await monitor.async_monitor(
                self.hass,
                runtime.tuya,
                runtime.gateway,
                devices,
                window_s=window_s,
                tuya_lock=tuya_lock,
                knx_lock=knx_lock,
            )
            self._monitor_error = None
        except Exception as err:  # noqa: BLE001
            _LOGGER.exception("实时监测失败")
            self._monitor_outcome = None
            self._monitor_error = str(err) or "未知错误"
        finally:
            runtime.scan_in_progress = False

    async def async_step_monitor_start(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        """Start (or resume) the monitor task + SHOW_PROGRESS."""
        runtime = self._scan_runtime()
        if runtime is None or getattr(runtime, "tuya", None) is None:
            return self.async_show_menu(step_id="monitor_no_tuya", menu_options=["init"])
        window_s = int(self._monitor_window_s)

        if self._monitor_task is None:
            channels = self._monitor_channels()
            if not channels:
                return self.async_show_menu(
                    step_id="monitor_no_channels", menu_options=["init"]
                )
            if getattr(runtime, "scan_in_progress", False):
                return self.async_show_menu(
                    step_id="monitor_busy", menu_options=["monitor_duration", "init"]
                )
            runtime.scan_in_progress = True
            self._monitor_outcome = None
            self._monitor_error = None
            snapshot = [dict(d) for d in (self._options().get(CONF_DEVICES) or [])]
            self._monitor_task = self.hass.async_create_task(
                self._async_run_monitor(runtime, snapshot, window_s)
            )
            return self.async_show_progress(
                step_id="monitor_start",
                progress_action="monitoring",
                description_placeholders={"window_s": str(window_s)},
                progress_task=self._monitor_task,
            )

        if not self._monitor_task.done():
            return self.async_show_progress(
                step_id="monitor_start",
                progress_action="monitoring",
                description_placeholders={"window_s": str(window_s)},
                progress_task=self._monitor_task,
            )

        task = self._monitor_task
        self._monitor_task = None
        try:
            task.result()
        except Exception as err:  # noqa: BLE001 - cancelled / unexpected
            self._monitor_outcome = None
            self._monitor_error = str(err) or "未知错误"
        return self.async_show_progress_done(next_step_id="monitor_result")

    def _show_monitor_error(self, error_text: str) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="monitor_error",
            menu_options=["monitor_again", "init"],
            description_placeholders={"error": error_text or "未知错误"},
        )

    async def async_step_monitor_result(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        outcome = self._monitor_outcome
        if outcome is None:
            return self._show_monitor_error(self._monitor_error or "未知错误")
        err = monitor.fatal_error(outcome)
        if err:
            self._monitor_error = err
            return self._show_monitor_error(err)
        return self.async_show_menu(
            step_id="monitor_result",
            menu_options=["monitor_again", "init"],
            description_placeholders={"result": monitor.render_result(outcome)},
        )

    async def async_step_monitor_again(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        self._monitor_outcome = None
        self._monitor_error = None
        self._monitor_task = None
        # 回到时长表单（保留上次选的时长作为默认），不直接开始
        return await self.async_step_monitor_duration()

    async def async_step_monitor_error(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        err = self._monitor_error
        if not err and self._monitor_outcome is not None:
            err = monitor.fatal_error(self._monitor_outcome)
        return self._show_monitor_error(err or "未知错误")

    async def async_step_monitor_busy(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="monitor_busy", menu_options=["monitor_duration", "init"]
        )

    async def async_step_monitor_no_tuya(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="monitor_no_tuya", menu_options=["init"]
        )

    async def async_step_monitor_no_channels(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="monitor_no_channels", menu_options=["init"]
        )

    # ------------------------------------------------------------------
    # 轮询参数
    # ------------------------------------------------------------------
    async def async_step_params(self, user_input: dict | None = None) -> ConfigFlowResult:
        options = self._options()
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_GATEWAY_POLL_INTERVAL,
                    default=options.get(
                        CONF_GATEWAY_POLL_INTERVAL, DEFAULT_GATEWAY_POLL_INTERVAL
                    ),
                ): vol.Any(int, str),
                vol.Required(
                    CONF_TUYA_POLL_INTERVAL,
                    default=options.get(CONF_TUYA_POLL_INTERVAL, DEFAULT_TUYA_POLL_INTERVAL),
                ): vol.Any(int, str),
            }
        )
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        if user_input is not None:
            values, problems = v.validate_poll_params(user_input)
            if problems:
                for p in problems:
                    errors.setdefault(p.field, p.key)
                placeholders["detail"] = problems[0].detail
                return self.async_show_form(
                    step_id="params",
                    data_schema=self.add_suggested_values_to_schema(schema, user_input),
                    errors=errors,
                    description_placeholders=placeholders,
                )
            options = dict(options)
            options.update(values)
            return self.async_create_entry(title="", data=options)
        return self.async_show_form(step_id="params", data_schema=schema)

    # ------------------------------------------------------------------
    # 设备表：选设备
    # ------------------------------------------------------------------
    async def async_step_devices(self, user_input: dict | None = None) -> ConfigFlowResult:
        devices = self._devices()
        choice_options = [
            SelectOptionDict(value=_NEW_DEVICE, label="➕ 新增设备…")
        ]
        for dev in devices:
            choice_options.append(
                SelectOptionDict(
                    value=str(dev.get("aid")),
                    label=f"{dev.get('name', dev.get('aid'))}（{dev.get('aid')}）",
                )
            )
        schema = vol.Schema(
            {
                vol.Required(_DEVICE_CHOICE): SelectSelector(
                    SelectSelectorConfig(
                        options=choice_options, mode=SelectSelectorMode.DROPDOWN
                    )
                )
            }
        )
        if user_input is not None:
            choice = user_input.get(_DEVICE_CHOICE)
            if choice == _NEW_DEVICE:
                self._edit_aid = None
                self._view_transport = None
                self._draft_name = None
                self._draft_type = None
                return await self.async_step_device_new()
            dev = self._device(choice)
            if dev is None:
                return self.async_show_form(
                    step_id="devices",
                    data_schema=schema,
                    errors={"base": "device_not_found"},
                )
            self._edit_aid = str(dev.get("aid"))
            self._view_transport = device_transport(dev)
            self._draft_name = None
            self._draft_type = None
            return await self.async_step_device_edit()
        return self.async_show_form(step_id="devices", data_schema=schema)

    async def async_step_device_new(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        schema = vol.Schema(
            {vol.Required("transport", default="tuya"): _select(_TRANSPORT_SELECT)}
        )
        if user_input is not None:
            self._edit_aid = None
            self._view_transport = str(user_input.get("transport") or "tuya")
            return await self.async_step_device_edit()
        return self.async_show_form(step_id="device_new", data_schema=schema)

    def _device_schema(self, dev: dict | None, transport: str) -> vol.Schema:
        fields: dict = {}
        current_type = str((dev or {}).get("type") or self._draft_type or "light")

        def _temp_default(key: str) -> str:
            value = (dev or {}).get(key)
            return "" if value is None else str(value)
        if dev is None:
            fields[vol.Required("aid", default="")] = _text_selector()
        fields[vol.Required("name", default=(dev or {}).get("name", self._draft_name or ""))] = (
            _text_selector()
        )
        fields[
            vol.Required("type", default=(dev or {}).get("type", self._draft_type or "light"))
        ] = _select(_TYPE_SELECT)
        fields[vol.Required("transport", default=transport)] = _select(_TRANSPORT_SELECT)
        if transport == "knx":
            fields[vol.Required("module", default=str((dev or {}).get("module") or ""))] = (
                _text_selector()
            )
            fields[
                vol.Required("state_dp", default=str((dev or {}).get("state_dp") or "1"))
            ] = _text_selector()
            fields[vol.Optional("temp_dp", default=str((dev or {}).get("temp_dp") or ""))] = (
                _text_selector()
            )
            fields[
                vol.Optional("temp_min", default=_temp_default("temp_min"))
            ] = _text_selector()
            fields[
                vol.Optional("temp_max", default=_temp_default("temp_max"))
            ] = _text_selector()
            fields[
                vol.Required(
                    "knx_yaml", default=v.format_knx_map((dev or {}).get("knx") or {})
                )
            ] = _text_selector(multiline=True)
        else:
            fields[vol.Required("cid", default=str((dev or {}).get("cid") or ""))] = _text_selector()
            fields[vol.Required("dp", default=str((dev or {}).get("dp") or ""))] = _text_selector()
            fields[
                vol.Required(
                    "state_dp",
                    default=str((dev or {}).get("state_dp") or (dev or {}).get("dp") or ""),
                )
            ] = _text_selector()
            fields[vol.Optional("temp_dp", default=str((dev or {}).get("temp_dp") or ""))] = (
                _text_selector()
            )
            fields[
                vol.Optional("temp_min", default=_temp_default("temp_min"))
            ] = _text_selector()
            fields[
                vol.Optional("temp_max", default=_temp_default("temp_max"))
            ] = _text_selector()
        if current_type == "curtain":
            # 仅窗帘显示「开合反向」；非 curtain 的 schema 里完全没有这个字段。
            fields[
                vol.Optional("invert", default=bool((dev or {}).get("invert")))
            ] = BooleanSelector()
        fields[vol.Optional(_DELETE_DEVICE, default=False)] = BooleanSelector()
        return vol.Schema(fields)

    def _device_placeholders(self, dev: dict | None, transport: str) -> dict[str, str]:
        return {
            "aid": str((dev or {}).get("aid") or "（新设备）"),
            "type": str((dev or {}).get("type") or self._draft_type or "light"),
            "transport": "KNX" if transport == "knx" else "Zigbee",
        }

    def _show_device_form(
        self,
        dev: dict | None,
        transport: str,
        suggested: dict | None = None,
        errors: dict | None = None,
        detail: str = "",
    ) -> ConfigFlowResult:
        schema = self._device_schema(dev, transport)
        if suggested:
            schema = self.add_suggested_values_to_schema(schema, suggested)
        return self.async_show_form(
            step_id="device_edit",
            data_schema=schema,
            errors=errors or {},
            description_placeholders={
                **self._device_placeholders(dev, transport),
                "detail": detail,
            },
        )

    async def async_step_device_edit(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        dev = self._device(self._edit_aid)
        transport = self._view_transport or (
            device_transport(dev) if dev is not None else "tuya"
        )

        if user_input is None:
            return self._show_device_form(dev, transport)

        submitted_transport = str(user_input.get("transport") or transport)
        if submitted_transport not in ("knx", "tuya"):
            submitted_transport = transport

        # 已有设备切换传输：先确认；确认后清空另一侧映射字段。
        if dev is not None and submitted_transport != transport:
            self._pending_switch = {
                "name": str(user_input.get("name") or ""),
                "type": str(user_input.get("type") or "light"),
                "transport": submitted_transport,
            }
            return await self.async_step_device_transport_confirm()

        # 新设备改传输：无需确认（还没有旧字段）
        if dev is None and submitted_transport != transport:
            self._view_transport = submitted_transport
            self._draft_name = str(user_input.get("name") or "")
            self._draft_type = str(user_input.get("type") or "light")
            return await self.async_step_device_edit()

        # 删除设备
        if bool(user_input.get(_DELETE_DEVICE)):
            if dev is None:
                return self._show_device_form(
                    dev, transport, errors={"base": "device_must_be_object"}
                )
            return await self.async_step_device_delete_confirm()

        return self._process_device_submit(dev, transport, user_input)

    def _process_device_submit(
        self, dev: dict | None, transport: str, user_input: dict
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        detail = ""
        raw: dict = {
            "name": user_input.get("name"),
            "type": user_input.get("type"),
        }
        # 只在最终 type == curtain 时把 invert 放进 raw；非 curtain 不放，
        # normalize_device 还会再挡一道（curtain→其它同次提交会丢掉 invert）。
        if str(raw.get("type") or "light").strip() == "curtain":
            raw["invert"] = bool(user_input.get("invert"))
        if dev is None:
            raw["aid"] = user_input.get("aid")
        else:
            raw["aid"] = dev.get("aid")

        if transport == "knx":
            raw["module"] = user_input.get("module")
            raw["state_dp"] = user_input.get("state_dp")
            knx, knx_probs = v.parse_knx_text(user_input.get("knx_yaml"))
            for p in knx_probs:
                errors.setdefault(p.field, p.key)
                detail = detail or p.detail
            raw["knx"] = knx
            if str(user_input.get("temp_dp") or "").strip():
                raw["temp_dp"] = user_input.get("temp_dp")
                raw["temp_min"] = user_input.get("temp_min")
                raw["temp_max"] = user_input.get("temp_max")
        else:
            raw["cid"] = user_input.get("cid")
            raw["dp"] = user_input.get("dp")
            raw["state_dp"] = user_input.get("state_dp")
            if str(user_input.get("temp_dp") or "").strip():
                raw["temp_dp"] = user_input.get("temp_dp")
                raw["temp_min"] = user_input.get("temp_min")
                raw["temp_max"] = user_input.get("temp_max")

        normalized, problems = v.normalize_device(raw, None)
        for p in problems:
            field = p.field or "base"
            if field == "knx":
                field = "knx_yaml"
            errors.setdefault(field, p.key)
            detail = detail or p.detail

        listed = self._devices()
        if dev is None and normalized.get("aid"):
            if any(d.get("aid") == normalized["aid"] for d in listed):
                errors.setdefault("aid", "duplicate_aid")
                detail = detail or normalized["aid"]

        if errors:
            return self._show_device_form(
                dev, transport, suggested=user_input, errors=errors, detail=detail
            )

        new_devices = [dict(d) for d in listed]
        if dev is None:
            new_devices.append(normalized)
        else:
            for i, d in enumerate(new_devices):
                if d.get("aid") == dev.get("aid"):
                    new_devices[i] = normalized
                    break
        counts = Counter(d.get("cid") for d in new_devices if d.get("cid"))
        for cid, n in counts.items():
            if n > 1:
                _LOGGER.warning(
                    "同一 cid 已被 %d 个 aid 使用，确认是否多回路。cid=%s", n, cid
                )
        return self._save_devices(new_devices)

    async def async_step_device_transport_confirm(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        pending = self._pending_switch or {}
        target = pending.get("transport", "tuya")
        if user_input is not None:
            if not user_input.get("confirm_switch"):
                return await self.async_step_devices()
            self._view_transport = target
            self._draft_name = pending.get("name") or None
            self._draft_type = pending.get("type") or None
            self._pending_switch = None
            return await self.async_step_device_edit()
        schema = vol.Schema(
            {vol.Required("confirm_switch", default=False): BooleanSelector()}
        )
        return self.async_show_form(
            step_id="device_transport_confirm",
            data_schema=schema,
            description_placeholders={
                "name": str(pending.get("name") or ""),
                "transport": "KNX" if target == "knx" else "Zigbee",
            },
        )

    async def async_step_device_delete_confirm(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        dev = self._device(self._edit_aid)
        if dev is None:
            return await self.async_step_devices()
        if user_input is not None:
            new_devices = [dict(d) for d in self._devices() if d.get("aid") != dev.get("aid")]
            self._edit_aid = None
            self._view_transport = None
            return self._save_devices(new_devices)
        return self.async_show_form(
            step_id="device_delete_confirm",
            data_schema=vol.Schema({}),
            description_placeholders={
                "name": str(dev.get("name") or ""),
                "aid": str(dev.get("aid") or ""),
            },
        )

    # ------------------------------------------------------------------
    # YAML 导入 / 导出
    # ------------------------------------------------------------------
    async def async_step_yaml(self, user_input: dict | None = None) -> ConfigFlowResult:
        export_yaml = v.export_options_yaml(self._options())
        schema = vol.Schema(
            {vol.Optional("config_yaml", default=""): _text_selector(multiline=True)}
        )
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {"export_yaml": export_yaml}
        if user_input is not None:
            text = str(user_input.get("config_yaml") or "")
            if not text.strip():
                errors["base"] = "invalid_import"
                placeholders["detail"] = ""
            else:
                try:
                    parsed = await self.hass.async_add_executor_job(v.parse_import_yaml, text)
                except v.ImportProblem as exc:
                    errors["base"] = exc.key
                    placeholders["detail"] = exc.detail
                else:
                    new_options = v.options_from_import(parsed)
                    self._pending_yaml = new_options
                    self._pending_yaml_summary = v.compare_summary(
                        self._options(), new_options
                    )
                    return await self.async_step_yaml_confirm()
            return self.async_show_form(
                step_id="yaml",
                data_schema=self.add_suggested_values_to_schema(schema, user_input),
                errors=errors,
                description_placeholders=placeholders,
            )
        return self.async_show_form(
            step_id="yaml", data_schema=schema, description_placeholders=placeholders
        )

    async def async_step_yaml_confirm(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            if self._pending_yaml is None:
                return await self.async_step_yaml()
            return self.async_create_entry(title="", data=self._pending_yaml)
        return self.async_show_form(
            step_id="yaml_confirm",
            data_schema=vol.Schema({}),
            description_placeholders={
                "summary": getattr(self, "_pending_yaml_summary", "")
            },
        )
