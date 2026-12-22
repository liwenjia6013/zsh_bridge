"""协议层回归：新集成里的 gateway/tuya_local 防御式解析与登录异常分类。"""
from __future__ import annotations

import requests

from custom_components.zsh_bridge import gateway as gwmod
from custom_components.zsh_bridge.tuya_local import _parse_online_tokens


def test_parse_load_modules_defensive_variants():
    mods, err = gwmod.parse_load_modules_data([
        {"module": "255", "name": "空调1", "online": None},
        {"moduleId": "256", "online": "true"},
    ])
    assert err is None
    assert [m["module"] for m in mods] == ["255", "256"]
    assert mods[1]["online"] is True

    for key in ("modules", "list", "data"):
        mods, err = gwmod.parse_load_modules_data({key: [{"module": "7"}]})
        assert err is None and [m["module"] for m in mods] == ["7"]

    mods, err = gwmod.parse_load_modules_data(
        [{"name": "room", "children": [{"moduleId": "77", "name": "M"}]}]
    )
    assert err is None and mods[0]["module"] == "77"

    mods, err = gwmod.parse_load_modules_data({"255": {"name": "A"}})
    assert err is None and mods[0]["module"] == "255"

    for bad in ("not json", {"foo": "bar"}, 42, [{"name": "no-id"}]):
        mods, err = gwmod.parse_load_modules_data(bad)
        assert mods == [] and err and "无法识别" in err


def test_online_tokens_parse():
    nodes, err = _parse_online_tokens(
        {"online": ["a", "b", {"cid": "c", "name": "N"}, "a"]}
    )
    assert err is None
    assert nodes == [
        {"cid": "a", "name": None},
        {"cid": "b", "name": None},
        {"cid": "c", "name": "N"},
    ]
    assert _parse_online_tokens({"onlineList": [{"nodeId": "x1"}]})[0][0]["cid"] == "x1"
    assert _parse_online_tokens({"online": []}) == ([], None)
    assert _parse_online_tokens({"foo": []})[1]
    assert _parse_online_tokens(None)[1]


class _Resp:
    def __init__(self, status=200, payload=None, bad_json=False):
        self.status_code = status
        self._payload = payload
        self._bad_json = bad_json

    def json(self):
        if self._bad_json:
            raise ValueError("not json")
        return self._payload


class _Session:
    def __init__(self, resp=None, exc=None):
        self.resp = resp
        self.exc = exc
        self.calls = []

    def post(self, url, data=None, timeout=None, **kwargs):
        self.calls.append({"url": url, "data": data, "timeout": timeout})
        if self.exc is not None:
            raise self.exc
        return self.resp

    def close(self):
        pass


def _gw(session):
    g = gwmod.Gateway("192.168.1.2", "admin", "pw", timeout=1)
    g.session = session
    return g


def test_login_checked_classification():
    g = _gw(_Session(resp=_Resp(200, {"code": "200"})))
    assert g.login_checked() is True
    assert g.logged_in is True

    g = _gw(_Session(resp=_Resp(200, {"code": "401"})))
    try:
        g.login_checked()
        raise AssertionError("expected GatewayAuthError")
    except gwmod.GatewayAuthError:
        pass
    assert g.logged_in is False

    g = _gw(_Session(resp=_Resp(401)))
    try:
        g.login_checked()
        raise AssertionError("expected GatewayAuthError")
    except gwmod.GatewayAuthError:
        pass

    for resp in (_Resp(500), _Resp(200, bad_json=True)):
        g = _gw(_Session(resp=resp))
        try:
            g.login_checked()
            raise AssertionError("expected GatewayConnectionError")
        except gwmod.GatewayConnectionError:
            pass

    g = _gw(_Session(exc=requests.Timeout("slow")))
    try:
        g.login_checked()
        raise AssertionError("expected GatewayConnectionError")
    except gwmod.GatewayConnectionError:
        pass


def test_query_knx_and_control_knx_payloads():
    session = _Session(resp=_Resp(200, {"code": "200", "data": {"1": 1, "2": 26}}))
    g = _gw(session)
    g.logged_in = True
    assert g.query_knx("255") == {"1": 1, "2": 26}
    assert session.calls[-1]["url"].endswith("method=queryKnx")
    assert session.calls[-1]["data"] == {"moduleId": "255"}

    session.resp = _Resp(200, {"code": "200"})
    assert g.control_knx("12/4/0", 2, 27) is True
    assert session.calls[-1]["data"] == {"addr": "12/4/0", "type": 2, "value": 27}
    assert g.last_control and g.last_control["ok"] is True


def test_gateway_parse_online_bool_aliases():
    assert gwmod._online_bool("yes") is True
    assert gwmod._online_bool("0") is False
    assert gwmod._online_bool("weird") is None
