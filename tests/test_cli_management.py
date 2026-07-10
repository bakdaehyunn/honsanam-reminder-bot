from pathlib import Path
import tomllib

import pytest

from life_reminder import cli
from life_reminder.confirmations import ConfirmationStore
from life_reminder.config import Settings, default_reminders_toml, load_env
from life_reminder.interactions import InteractionStore
from life_reminder.rules import kst_datetime


def make_settings(tmp_path: Path) -> Settings:
    reminders = tmp_path / "reminders.toml"
    reminders.write_text(default_reminders_toml(), encoding="utf-8")
    return Settings(
        telegram_bot_token="token",
        telegram_reminder_chat_id="-100",
        timezone="Asia/Seoul",
        root=tmp_path,
        env_file=tmp_path / ".env",
        reminders_file=reminders,
        config_dir=tmp_path / ".local/config",
        management_file=tmp_path / ".local/config/reminders.json",
        pattern_file=tmp_path / ".local/config/message_patterns.json",
        state_dir=tmp_path / ".local/state",
        log_dir=tmp_path / ".local/logs",
    )


def test_cli_add_update_disable_list_validate(tmp_path, monkeypatch, capsys) -> None:
    settings = make_settings(tmp_path)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)

    assert cli.main(
        [
            "add",
            "custom",
            "--id",
            "water-plants",
            "--title",
            "화분 물주기",
            "--kind",
            "weekly",
            "--weekday",
            "sat",
            "--time",
            "09:00",
            "--action",
            "화분 물주기",
        ]
    ) == 0
    assert "added water-plants" in capsys.readouterr().out

    assert cli.main(["update", "water-plants", "--time", "09:30"]) == 0
    assert "updated water-plants" in capsys.readouterr().out

    assert cli.main(["disable", "water-plants"]) == 0
    assert "updated water-plants" in capsys.readouterr().out

    assert cli.main(["list", "--json"]) == 0
    output = capsys.readouterr().out
    assert '"id": "water-plants"' in output
    assert '"enabled": false' in output

    assert cli.main(["validate"]) == 0
    assert "valid" in capsys.readouterr().out


def test_cli_pattern_set(tmp_path, monkeypatch, capsys) -> None:
    settings = make_settings(tmp_path)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)

    assert cli.main(["pattern", "set", "--prefix", "알림", "--schedule-label", "시점"]) == 0
    output = capsys.readouterr().out
    assert '"prefix": "알림"' in output
    assert '"schedule_label": "시점"' in output


def test_cli_discover_chat_prints_plain_latest_chat_id(tmp_path, monkeypatch, capsys) -> None:
    settings = make_settings(tmp_path)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def get_updates(self) -> dict[str, object]:
            return {
                "ok": True,
                "result": [
                    {"message": {"chat": {"id": 123, "first_name": "Dae"}}},
                    {"message": {"chat": {"id": -100456, "title": "생활알림방", "type": "group"}}},
                ],
            }

    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert cli.main(["discover-chat", "--plain"]) == 0
    assert capsys.readouterr().out.strip() == "-100456"


def test_cli_setup_help_is_available(capsys) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["setup", "--help"])

    assert exc.value.code == 0
    assert "usage: honsanam-reminder setup" in capsys.readouterr().out


def test_setup_non_interactive_writes_env_without_printing_secret(tmp_path, monkeypatch, capsys) -> None:
    settings = make_settings(tmp_path)

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def get_me(self) -> dict[str, object]:
            return {"ok": True, "result": {"username": "honsanam_bot"}}

    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert (
        cli.setup_cmd(
            settings,
            dry_run=False,
            non_interactive=True,
            telegram_bot_token="secret-token",
            telegram_chat_id="-100123",
            timezone="Asia/Seoul",
            install_launchd=False,
        )
        == 0
    )

    env = load_env(settings.env_file)
    assert env["TELEGRAM_BOT_TOKEN"] == "secret-token"
    assert env["TELEGRAM_REMINDER_CHAT_ID"] == "-100123"
    assert env["LIFE_REMINDER_TIMEZONE"] == "Asia/Seoul"
    assert "secret-token" not in capsys.readouterr().out


def test_setup_non_interactive_discovers_chat_id(tmp_path, monkeypatch) -> None:
    settings = make_settings(tmp_path)

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def get_updates(self) -> dict[str, object]:
            return {"ok": True, "result": [{"message": {"chat": {"id": -100456, "title": "생활알림방"}}}]}

        def get_me(self) -> dict[str, object]:
            return {"ok": True, "result": {"username": "honsanam_bot"}}

    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert (
        cli.setup_cmd(
            settings,
            dry_run=False,
            non_interactive=True,
            telegram_bot_token="secret-token",
            telegram_chat_id=None,
            timezone="Asia/Seoul",
            install_launchd=False,
        )
        == 0
    )

    assert load_env(settings.env_file)["TELEGRAM_REMINDER_CHAT_ID"] == "-100456"


def test_setup_stops_when_doctor_fails(tmp_path, monkeypatch, capsys) -> None:
    settings = make_settings(tmp_path)

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)
    monkeypatch.setattr(cli, "doctor_cmd", lambda configured: 1)

    assert (
        cli.setup_cmd(
            settings,
            dry_run=False,
            non_interactive=True,
            telegram_bot_token="secret-token",
            telegram_chat_id="-100123",
            timezone="Asia/Seoul",
            install_launchd=False,
        )
        == 1
    )

    out = capsys.readouterr().out
    assert "setup configured but not ready" in out
    assert "setup complete" not in out


def test_discover_chat_for_setup_requires_interactive_confirmation(monkeypatch, capsys) -> None:
    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def get_updates(self) -> dict[str, object]:
            return {"ok": True, "result": [{"message": {"chat": {"id": -100456, "title": "생활알림방"}}}]}

    answers = iter(["y", "", "n"])
    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))

    assert cli.discover_chat_for_setup("token", dry_run=False, non_interactive=False) == ""
    out = capsys.readouterr().out
    assert "chat_id: -100456" in out
    assert "title: 생활알림방" in out


def test_setup_non_interactive_can_install_launchd_when_requested(tmp_path, monkeypatch) -> None:
    settings = make_settings(tmp_path)
    calls: list[tuple[Path, bool]] = []

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def get_me(self) -> dict[str, object]:
            return {"ok": True, "result": {"username": "honsanam_bot"}}

    def fake_install_launch_agent(root: Path, dry_run: bool) -> int:
        calls.append((root, dry_run))
        return 0

    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)
    monkeypatch.setattr(cli, "install_launch_agent", fake_install_launch_agent)
    monkeypatch.setattr(cli.sys, "platform", "darwin")

    assert (
        cli.setup_cmd(
            settings,
            dry_run=False,
            non_interactive=True,
            telegram_bot_token="secret-token",
            telegram_chat_id="-100123",
            timezone="Asia/Seoul",
            install_launchd=True,
        )
        == 0
    )
    assert calls == [(tmp_path, False)]


def test_setup_non_interactive_fails_when_chat_id_is_missing(tmp_path, monkeypatch, capsys) -> None:
    settings = make_settings(tmp_path)

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def get_updates(self) -> dict[str, object]:
            return {"ok": True, "result": []}

    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert (
        cli.setup_cmd(
            settings,
            dry_run=False,
            non_interactive=True,
            telegram_bot_token="secret-token",
            telegram_chat_id=None,
            timezone="Asia/Seoul",
            install_launchd=False,
        )
        == 1
    )
    assert "Telegram reminder chat id is required" in capsys.readouterr().out


def test_prompt_setup_value_keeps_existing_value_on_empty_input(monkeypatch) -> None:
    monkeypatch.setattr("builtins.input", lambda prompt: "")

    assert cli.prompt_setup_value("Timezone", "Asia/Seoul", secret=False) == "Asia/Seoul"


def test_cli_show_uses_effective_fixed_config(tmp_path, monkeypatch, capsys) -> None:
    settings = make_settings(tmp_path)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)

    assert cli.main(["show", "bathroom-cleaning", "--json"]) == 0
    output = capsys.readouterr().out
    assert '"id": "bathroom-cleaning"' in output
    assert '"title": "화장실 청소"' in output
    assert '"time": "10:30"' in output
    assert '"action": "화장실 청소하기"' in output
    assert '"base_date": "2026-05-17"' in output


def test_poll_replies_processes_yes_callback_and_stores_offset(tmp_path, monkeypatch, capsys) -> None:
    settings = make_settings(tmp_path)
    store = ConfirmationStore(settings.state_dir / "confirmations.json")
    store.upsert_pending(
        confirmation_id="haircut-booking-2026-06-07",
        reminder_id="haircut-booking-2026-06-07",
        title="미용실 예약",
        message="message",
        prompt="미용실 예약했나요?",
        scheduled_at=kst_datetime("2026-06-01", "08:45"),
        prompted_at=kst_datetime("2026-06-01", "08:45"),
        followup_days=7,
    )
    answered_callbacks = []

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def get_updates(self, offset=None, timeout=None, allowed_updates=None) -> dict[str, object]:
            assert offset is None
            assert timeout == 0
            assert allowed_updates == ["callback_query"]
            return {
                "ok": True,
                "result": [
                    {
                        "update_id": 100,
                        "callback_query": {
                            "id": "cb-1",
                            "data": "confirm:haircut-booking-2026-06-07:yes",
                        },
                    }
                ],
            }

        def answer_callback_query(self, callback_query_id: str, text: str = "") -> None:
            answered_callbacks.append((callback_query_id, text))

    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert cli.poll_replies_cmd(settings) == 0
    assert store.get("haircut-booking-2026-06-07")["status"] == "completed"
    assert store.offset() == 101
    assert answered_callbacks == [("cb-1", "완료 처리했습니다.")]
    assert "answered haircut-booking-2026-06-07: yes" in capsys.readouterr().out


def test_poll_replies_processes_no_callback_without_completion(tmp_path, monkeypatch) -> None:
    settings = make_settings(tmp_path)
    store = ConfirmationStore(settings.state_dir / "confirmations.json")
    store.upsert_pending(
        confirmation_id="haircut-booking-2026-06-07",
        reminder_id="haircut-booking-2026-06-07",
        title="미용실 예약",
        message="message",
        prompt="미용실 예약했나요?",
        scheduled_at=kst_datetime("2026-06-01", "08:45"),
        prompted_at=kst_datetime("2026-06-01", "08:45"),
        followup_days=7,
    )
    store.update_offset(101)

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def get_updates(self, offset=None, timeout=None, allowed_updates=None) -> dict[str, object]:
            assert offset == 101
            assert timeout == 0
            assert allowed_updates == ["callback_query"]
            return {
                "ok": True,
                "result": [
                    {
                        "update_id": 101,
                        "callback_query": {
                            "id": "cb-2",
                            "data": "confirm:haircut-booking-2026-06-07:no",
                        },
                    }
                ],
            }

        def answer_callback_query(self, callback_query_id: str, text: str = "") -> None:
            pass

    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert cli.poll_replies_cmd(settings) == 0
    item = store.get("haircut-booking-2026-06-07")
    assert item["status"] == "pending"
    assert item["last_answer"] == "no"
    assert store.offset() == 102


def test_poll_replies_keeps_answer_when_callback_ack_fails(tmp_path, monkeypatch, capsys) -> None:
    settings = make_settings(tmp_path)
    store = ConfirmationStore(settings.state_dir / "confirmations.json")
    store.upsert_pending(
        confirmation_id="haircut-booking-2026-06-07",
        reminder_id="haircut-booking-2026-06-07",
        title="미용실 예약",
        message="message",
        prompt="미용실 예약했나요?",
        scheduled_at=kst_datetime("2026-06-01", "08:45"),
        prompted_at=kst_datetime("2026-06-01", "08:45"),
        followup_days=7,
    )

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def get_updates(self, offset=None, timeout=None, allowed_updates=None) -> dict[str, object]:
            assert timeout == 0
            assert allowed_updates == ["callback_query"]
            return {
                "ok": True,
                "result": [
                    {
                        "update_id": 200,
                        "callback_query": {
                            "id": "expired-callback",
                            "data": "confirm:haircut-booking-2026-06-07:no",
                        },
                    }
                ],
            }

        def answer_callback_query(self, callback_query_id: str, text: str = "") -> None:
            raise RuntimeError("callback query is too old")

    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert cli.poll_replies_cmd(settings) == 0
    item = store.get("haircut-booking-2026-06-07")
    assert item["status"] == "pending"
    assert item["last_answer"] == "no"
    out = capsys.readouterr().out
    assert "[WARN] Telegram answerCallbackQuery failed" in out
    assert "answered haircut-booking-2026-06-07: no" in out


def test_poll_replies_records_interaction_done_callback(tmp_path, monkeypatch, capsys) -> None:
    settings = make_settings(tmp_path)
    store = InteractionStore(settings.state_dir / "interactions.json")
    store.upsert_sent(
        interaction_id="trash-20260616-2000",
        reminder_id="trash-2026-06-16",
        title="분리수거",
        action="내놨음",
        scheduled_at=kst_datetime("2026-06-16", "20:00"),
    )
    answered_callbacks = []

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def get_updates(self, offset=None, timeout=None, allowed_updates=None) -> dict[str, object]:
            assert allowed_updates == ["callback_query"]
            return {
                "ok": True,
                "result": [
                    {
                        "update_id": 300,
                        "callback_query": {
                            "id": "cb-300",
                            "data": "interact:trash-20260616-2000:done",
                        },
                    }
                ],
            }

        def answer_callback_query(self, callback_query_id: str, text: str = "") -> None:
            answered_callbacks.append((callback_query_id, text))

    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert cli.poll_replies_cmd(settings) == 0
    item = store.list_items()[0]
    assert item["selected_response"] == "done"
    assert item["telegram_update_id"] == 300
    assert answered_callbacks == [("cb-300", "처리되었습니다.")]
    assert "interacted trash-20260616-2000: done" in capsys.readouterr().out


def test_poll_replies_records_interaction_later_and_checked_callbacks(tmp_path, monkeypatch) -> None:
    settings = make_settings(tmp_path)
    store = InteractionStore(settings.state_dir / "interactions.json")
    store.upsert_sent(
        interaction_id="trash-20260616-2000",
        reminder_id="trash-2026-06-16",
        title="분리수거",
        action="내놨음",
        scheduled_at=kst_datetime("2026-06-16", "20:00"),
    )
    store.upsert_sent(
        interaction_id="mac-status-20260620-1000",
        reminder_id="mac-status-2026-06-20",
        title="맥북 상태점검",
        action="확인했음",
        scheduled_at=kst_datetime("2026-06-20", "10:00"),
    )
    answered_callbacks = []

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def get_updates(self, offset=None, timeout=None, allowed_updates=None) -> dict[str, object]:
            return {
                "ok": True,
                "result": [
                    {
                        "update_id": 301,
                        "callback_query": {
                            "id": "cb-301",
                            "data": "interact:trash-20260616-2000:later",
                        },
                    },
                    {
                        "update_id": 302,
                        "callback_query": {
                            "id": "cb-302",
                            "data": "interact:mac-status-20260620-1000:checked",
                        },
                    },
                ],
            }

        def answer_callback_query(self, callback_query_id: str, text: str = "") -> None:
            answered_callbacks.append((callback_query_id, text))

    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert cli.poll_replies_cmd(settings) == 0
    items = {item["interaction_id"]: item for item in store.list_items()}
    assert items["trash-20260616-2000"]["selected_response"] == "later"
    assert items["mac-status-20260620-1000"]["selected_response"] == "checked"
    assert ("cb-301", "나중에 기록했습니다.") in answered_callbacks
    assert ("cb-302", "처리되었습니다.") in answered_callbacks


def test_poll_replies_updates_confirmation_message_status_buttons(tmp_path, monkeypatch) -> None:
    settings = make_settings(tmp_path)
    store = ConfirmationStore(settings.state_dir / "confirmations.json")
    for confirmation_id in ("haircut-booking-2026-06-07", "haircut-booking-2026-07-05"):
        store.upsert_pending(
            confirmation_id=confirmation_id,
            reminder_id=confirmation_id,
            title="미용실 예약",
            message="message",
            prompt="미용실 예약했나요?",
            scheduled_at=kst_datetime("2026-06-01", "08:45"),
            prompted_at=kst_datetime("2026-06-01", "08:45"),
            followup_days=7,
        )
    edits = []

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def get_updates(self, offset=None, timeout=None, allowed_updates=None) -> dict[str, object]:
            return {
                "ok": True,
                "result": [
                    {
                        "update_id": 310,
                        "callback_query": {
                            "id": "cb-310",
                            "data": "confirm:haircut-booking-2026-06-07:yes",
                            "message": {"message_id": 7001, "chat": {"id": -200}},
                        },
                    },
                    {
                        "update_id": 311,
                        "callback_query": {
                            "id": "cb-311",
                            "data": "confirm:haircut-booking-2026-07-05:no",
                            "message": {"message_id": 7002, "chat": {"id": -200}},
                        },
                    },
                ],
            }

        def answer_callback_query(self, callback_query_id: str, text: str = "") -> None:
            pass

        def edit_message_reply_markup(self, message_id: int, reply_markup, chat_id=None) -> None:
            edits.append((message_id, reply_markup, chat_id))

    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert cli.poll_replies_cmd(settings) == 0

    assert store.get("haircut-booking-2026-06-07")["status"] == "completed"
    assert store.get("haircut-booking-2026-07-05")["status"] == "pending"
    assert edits[0][0] == 7001
    assert edits[0][1]["inline_keyboard"][0][0]["text"] == "✅ 예약 완료"
    assert edits[0][1]["inline_keyboard"][0][0]["callback_data"] == "noop:confirmation:yes"
    assert edits[0][2] == -200
    assert edits[1][0] == 7002
    assert edits[1][1]["inline_keyboard"][0][0]["text"] == "⏳ 아직 예약 안 함"
    assert edits[1][1]["inline_keyboard"][0][0]["callback_data"] == "noop:confirmation:no"


def test_poll_replies_updates_interaction_message_status_buttons(tmp_path, monkeypatch) -> None:
    settings = make_settings(tmp_path)
    store = InteractionStore(settings.state_dir / "interactions.json")
    for interaction_id, title, action in (
        ("trash-20260616-2000", "분리수거", "내놨음"),
        ("cleaning-20260620-1400", "주말 청소", "청소했음"),
        ("mac-status-20260620-1000", "맥북 상태점검", "확인했음"),
    ):
        store.upsert_sent(
            interaction_id=interaction_id,
            reminder_id=interaction_id,
            title=title,
            action=action,
            scheduled_at=kst_datetime("2026-06-20", "10:00"),
        )
    edits = []

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def get_updates(self, offset=None, timeout=None, allowed_updates=None) -> dict[str, object]:
            return {
                "ok": True,
                "result": [
                    {
                        "update_id": 320,
                        "callback_query": {
                            "id": "cb-320",
                            "data": "interact:trash-20260616-2000:done",
                            "message": {"message_id": 8001, "chat": {"id": -200}},
                        },
                    },
                    {
                        "update_id": 321,
                        "callback_query": {
                            "id": "cb-321",
                            "data": "interact:cleaning-20260620-1400:later",
                            "message": {"message_id": 8002, "chat": {"id": -200}},
                        },
                    },
                    {
                        "update_id": 322,
                        "callback_query": {
                            "id": "cb-322",
                            "data": "interact:mac-status-20260620-1000:checked",
                            "message": {"message_id": 8003, "chat": {"id": -200}},
                        },
                    },
                ],
            }

        def answer_callback_query(self, callback_query_id: str, text: str = "") -> None:
            pass

        def edit_message_reply_markup(self, message_id: int, reply_markup, chat_id=None) -> None:
            edits.append((message_id, reply_markup, chat_id))

    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert cli.poll_replies_cmd(settings) == 0

    items = {item["interaction_id"]: item for item in store.list_items()}
    assert items["trash-20260616-2000"]["selected_response"] == "done"
    assert items["cleaning-20260620-1400"]["selected_response"] == "later"
    assert items["mac-status-20260620-1000"]["selected_response"] == "checked"
    assert edits[0][1]["inline_keyboard"][0][0]["text"] == "✅ 처리됨"
    assert edits[0][1]["inline_keyboard"][0][0]["callback_data"] == "noop:interaction:done"
    assert edits[1][1]["inline_keyboard"][0][0]["text"] == "⏳ 나중에"
    assert edits[1][1]["inline_keyboard"][0][0]["callback_data"] == "noop:interaction:later"
    assert edits[2][1]["inline_keyboard"][0][0]["text"] == "✅ 확인됨"
    assert edits[2][1]["inline_keyboard"][0][0]["callback_data"] == "noop:interaction:checked"


def test_poll_replies_keeps_state_when_message_edit_fails(tmp_path, monkeypatch, capsys) -> None:
    settings = make_settings(tmp_path)
    store = InteractionStore(settings.state_dir / "interactions.json")
    store.upsert_sent(
        interaction_id="trash-20260616-2000",
        reminder_id="trash-2026-06-16",
        title="분리수거",
        action="내놨음",
        scheduled_at=kst_datetime("2026-06-16", "20:00"),
    )

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def get_updates(self, offset=None, timeout=None, allowed_updates=None) -> dict[str, object]:
            return {
                "ok": True,
                "result": [
                    {
                        "update_id": 330,
                        "callback_query": {
                            "id": "cb-330",
                            "data": "interact:trash-20260616-2000:done",
                            "message": {"message_id": 9001, "chat": {"id": -200}},
                        },
                    }
                ],
            }

        def answer_callback_query(self, callback_query_id: str, text: str = "") -> None:
            pass

        def edit_message_reply_markup(self, message_id: int, reply_markup, chat_id=None) -> None:
            raise RuntimeError("message can't be edited")

    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert cli.poll_replies_cmd(settings) == 0

    assert store.list_items()[0]["selected_response"] == "done"
    assert "[WARN] Telegram editMessageReplyMarkup failed: message can't be edited" in capsys.readouterr().out


def test_poll_replies_records_state_when_callback_message_is_missing(tmp_path, monkeypatch) -> None:
    settings = make_settings(tmp_path)
    store = InteractionStore(settings.state_dir / "interactions.json")
    store.upsert_sent(
        interaction_id="trash-20260616-2000",
        reminder_id="trash-2026-06-16",
        title="분리수거",
        action="내놨음",
        scheduled_at=kst_datetime("2026-06-16", "20:00"),
    )
    edit_calls = []

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def get_updates(self, offset=None, timeout=None, allowed_updates=None) -> dict[str, object]:
            return {
                "ok": True,
                "result": [
                    {
                        "update_id": 340,
                        "callback_query": {
                            "id": "cb-340",
                            "data": "interact:trash-20260616-2000:later",
                        },
                    }
                ],
            }

        def answer_callback_query(self, callback_query_id: str, text: str = "") -> None:
            pass

        def edit_message_reply_markup(self, message_id: int, reply_markup, chat_id=None) -> None:
            edit_calls.append((message_id, reply_markup, chat_id))

    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert cli.poll_replies_cmd(settings) == 0

    assert store.list_items()[0]["selected_response"] == "later"
    assert edit_calls == []


def test_poll_replies_ignores_noop_callback_without_state_change(tmp_path, monkeypatch, capsys) -> None:
    settings = make_settings(tmp_path)
    answered_callbacks = []

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def get_updates(self, offset=None, timeout=None, allowed_updates=None) -> dict[str, object]:
            return {
                "ok": True,
                "result": [
                    {
                        "update_id": 350,
                        "callback_query": {
                            "id": "cb-350",
                            "data": "noop:interaction:done",
                            "message": {"message_id": 9101, "chat": {"id": -200}},
                        },
                    }
                ],
            }

        def answer_callback_query(self, callback_query_id: str, text: str = "") -> None:
            answered_callbacks.append((callback_query_id, text))

        def edit_message_reply_markup(self, message_id: int, reply_markup, chat_id=None) -> None:
            raise AssertionError("noop callbacks should not edit messages")

    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert cli.poll_replies_cmd(settings) == 0

    assert answered_callbacks == [("cb-350", "이미 처리되었습니다.")]
    assert InteractionStore(settings.state_dir / "interactions.json").list_items() == []
    assert "ignored noop callback" in capsys.readouterr().out


def test_poll_replies_watch_uses_long_polling_and_can_stop_in_tests(tmp_path, monkeypatch, capsys) -> None:
    settings = make_settings(tmp_path)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    calls = []

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def get_updates(self, offset=None, timeout=None, allowed_updates=None) -> dict[str, object]:
            calls.append((offset, timeout, allowed_updates))
            return {"ok": True, "result": []}

    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert cli.main(["poll-replies", "--watch", "--watch-iterations", "2"]) == 0
    assert calls == [
        (None, 50, ["callback_query"]),
        (None, 50, ["callback_query"]),
    ]
    assert "Watching Telegram button replies." in capsys.readouterr().out


def test_poll_replies_watch_handles_api_errors_and_continues(tmp_path, monkeypatch, capsys) -> None:
    settings = make_settings(tmp_path)
    calls = 0

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def get_updates(self, offset=None, timeout=None, allowed_updates=None) -> dict[str, object]:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise RuntimeError("network down")
            return {"ok": True, "result": []}

    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)
    monkeypatch.setattr(cli.time_module, "sleep", lambda seconds: None)

    assert cli.poll_replies_cmd(settings, watch=True, watch_iterations=2) == 0
    assert calls == 2
    assert "[WARN] Telegram getUpdates failed: network down" in capsys.readouterr().out


def test_pending_and_answer_commands(tmp_path, capsys) -> None:
    settings = make_settings(tmp_path)
    store = ConfirmationStore(settings.state_dir / "confirmations.json")
    store.upsert_pending(
        confirmation_id="haircut-booking-2026-06-07",
        reminder_id="haircut-booking-2026-06-07",
        title="미용실 예약",
        message="message",
        prompt="미용실 예약했나요?",
        scheduled_at=kst_datetime("2026-06-01", "08:45"),
        prompted_at=kst_datetime("2026-06-01", "08:45"),
        followup_days=7,
    )

    assert cli.pending_cmd(settings, json_output=False) == 0
    assert "haircut-booking-2026-06-07" in capsys.readouterr().out

    assert cli.answer_cmd(settings, "haircut-booking-2026-06-07", "yes") == 0
    assert store.get("haircut-booking-2026-06-07")["status"] == "completed"


def test_interactions_command_lists_stored_interactions(tmp_path, capsys) -> None:
    settings = make_settings(tmp_path)
    store = InteractionStore(settings.state_dir / "interactions.json")
    store.upsert_sent(
        interaction_id="trash-20260616-2000",
        reminder_id="trash-2026-06-16",
        title="분리수거",
        action="내놨음",
        scheduled_at=kst_datetime("2026-06-16", "20:00"),
    )
    store.record_response(
        interaction_id="trash-20260616-2000",
        response="done",
        responded_at=kst_datetime("2026-06-16", "20:05"),
        telegram_update_id=123,
    )

    assert cli.interactions_cmd(settings, json_output=False) == 0
    output = capsys.readouterr().out
    assert "trash-20260616-2000" in output
    assert "done" in output

    assert cli.interactions_cmd(settings, json_output=True) == 0
    assert '"selected_response": "done"' in capsys.readouterr().out


def test_run_once_sends_haircut_confirmation_with_buttons(tmp_path, monkeypatch) -> None:
    settings = make_settings(tmp_path)
    sent = []

    class FixedDatetime(cli.datetime):
        @classmethod
        def now(cls, tz=None):
            return kst_datetime("2026-06-01", "08:45")

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def send_message(self, text: str, reply_markup=None) -> None:
            sent.append((text, reply_markup))

    monkeypatch.setattr(cli, "datetime", FixedDatetime)
    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert cli.run_once_cmd(settings, dry_run=False) == 0
    assert len(sent) == 1
    assert "미용실 예약했나요?" in sent[0][0]
    assert sent[0][1]["inline_keyboard"][0][0]["callback_data"] == "confirm:haircut-booking-2026-06-07:yes"
    assert sent[0][1]["inline_keyboard"][0][0]["text"] == "예약했음"
    assert sent[0][1]["inline_keyboard"][0][1]["text"] == "아직"
    assert ConfirmationStore(settings.state_dir / "confirmations.json").get("haircut-booking-2026-06-07")["status"] == "pending"


def test_run_once_does_not_resend_pending_confirmation_before_followup(tmp_path, monkeypatch) -> None:
    settings = make_settings(tmp_path)
    sent = []
    store = ConfirmationStore(settings.state_dir / "confirmations.json")
    store.upsert_pending(
        confirmation_id="haircut-booking-2026-06-07",
        reminder_id="haircut-booking-2026-06-07",
        title="미용실 예약",
        message="message",
        prompt="미용실 예약했나요?",
        scheduled_at=kst_datetime("2026-06-01", "08:45"),
        prompted_at=kst_datetime("2026-06-01", "08:45"),
        followup_days=7,
    )

    class FixedDatetime(cli.datetime):
        @classmethod
        def now(cls, tz=None):
            return kst_datetime("2026-06-08", "08:40")

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def send_message(self, text: str, reply_markup=None) -> None:
            sent.append((text, reply_markup))

    monkeypatch.setattr(cli, "datetime", FixedDatetime)
    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert cli.run_once_cmd(settings, dry_run=False) == 0
    assert sent == []


def test_run_once_resends_pending_confirmation_after_followup_days(tmp_path, monkeypatch) -> None:
    settings = make_settings(tmp_path)
    sent = []
    store = ConfirmationStore(settings.state_dir / "confirmations.json")
    store.upsert_pending(
        confirmation_id="haircut-booking-2026-06-07",
        reminder_id="haircut-booking-2026-06-07",
        title="미용실 예약",
        message="message",
        prompt="미용실 예약했나요?",
        scheduled_at=kst_datetime("2026-06-01", "08:45"),
        prompted_at=kst_datetime("2026-06-01", "08:45"),
        followup_days=7,
    )

    class FixedDatetime(cli.datetime):
        @classmethod
        def now(cls, tz=None):
            return kst_datetime("2026-06-08", "08:45")

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def send_message(self, text: str, reply_markup=None) -> None:
            sent.append((text, reply_markup))

    monkeypatch.setattr(cli, "datetime", FixedDatetime)
    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert cli.run_once_cmd(settings, dry_run=False) == 0
    assert len(sent) == 1
    assert "미용실 예약했나요?" in sent[0][0]
    assert store.get("haircut-booking-2026-06-07")["last_prompted_at"] == "2026-06-08T08:45:00+09:00"


def test_run_once_suppresses_completed_confirmation_followup(tmp_path, monkeypatch) -> None:
    settings = make_settings(tmp_path)
    sent = []
    store = ConfirmationStore(settings.state_dir / "confirmations.json")
    store.upsert_pending(
        confirmation_id="haircut-booking-2026-06-07",
        reminder_id="haircut-booking-2026-06-07",
        title="미용실 예약",
        message="message",
        prompt="미용실 예약했나요?",
        scheduled_at=kst_datetime("2026-06-01", "08:45"),
        prompted_at=kst_datetime("2026-06-01", "08:45"),
        followup_days=7,
    )
    store.mark_answer("haircut-booking-2026-06-07", "yes", kst_datetime("2026-06-01", "09:00"))

    class FixedDatetime(cli.datetime):
        @classmethod
        def now(cls, tz=None):
            return kst_datetime("2026-06-08", "08:45")

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def send_message(self, text: str, reply_markup=None) -> None:
            sent.append((text, reply_markup))

    monkeypatch.setattr(cli, "datetime", FixedDatetime)
    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert cli.run_once_cmd(settings, dry_run=False) == 0
    assert sent == []


def test_run_once_sends_non_confirmation_reminders_with_interaction_buttons(tmp_path, monkeypatch) -> None:
    settings = make_settings(tmp_path)
    sent = []

    class FixedDatetime(cli.datetime):
        @classmethod
        def now(cls, tz=None):
            return kst_datetime("2026-05-19", "20:00")

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def send_message(self, text: str, reply_markup=None) -> None:
            sent.append((text, reply_markup))

    monkeypatch.setattr(cli, "datetime", FixedDatetime)
    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert cli.run_once_cmd(settings, dry_run=False) == 0
    assert len(sent) == 1
    assert "분리수거" in sent[0][0]
    assert sent[0][1]["inline_keyboard"][0][0]["text"] == "내놨음"
    callback_data = sent[0][1]["inline_keyboard"][0][0]["callback_data"]
    assert callback_data.startswith("interact:i-202605192000-")
    assert callback_data.endswith(":done")
    assert sent[0][1]["inline_keyboard"][0][1]["text"] == "나중에"
    interaction_id = callback_data.split(":")[1]
    interactions = InteractionStore(settings.state_dir / "interactions.json").list_items()
    assert interactions[0]["interaction_id"] == interaction_id
    assert interactions[0]["reminder_id"] == "trash-2026-05-19"
    assert interactions[0]["selected_response"] is None
    assert ConfirmationStore(settings.state_dir / "confirmations.json").pending_items() == []


def test_run_once_does_not_duplicate_send_when_sender_runs_repeatedly(tmp_path, monkeypatch) -> None:
    settings = make_settings(tmp_path)
    sent = []

    class FixedDatetime(cli.datetime):
        @classmethod
        def now(cls, tz=None):
            return kst_datetime("2026-05-19", "20:00")

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def send_message(self, text: str, reply_markup=None) -> None:
            sent.append((text, reply_markup))

    monkeypatch.setattr(cli, "datetime", FixedDatetime)
    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert cli.run_once_cmd(settings, dry_run=False) == 0
    assert cli.run_once_cmd(settings, dry_run=False) == 0

    assert len(sent) == 1
    assert "분리수거" in sent[0][0]


def test_run_once_sends_custom_reminder_at_non_calendar_interval_time(tmp_path, monkeypatch) -> None:
    settings = make_settings(tmp_path)
    sent = []

    cli.add_custom(
        settings.management_file,
        {
            "id": "take-vitamins",
            "title": "비타민",
            "kind": "weekly",
            "weekday": "fri",
            "time": "09:30",
            "action": "비타민 챙기기",
        },
    )

    class FixedDatetime(cli.datetime):
        @classmethod
        def now(cls, tz=None):
            return kst_datetime("2026-05-22", "09:30")

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def send_message(self, text: str, reply_markup=None) -> None:
            sent.append((text, reply_markup))

    monkeypatch.setattr(cli, "datetime", FixedDatetime)
    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert cli.run_once_cmd(settings, dry_run=False) == 0

    assert len(sent) == 1
    assert "비타민" in sent[0][0]
    assert "비타민 챙기기" in sent[0][0]


def test_run_once_sends_mac_status_with_checked_only_button(tmp_path, monkeypatch) -> None:
    settings = make_settings(tmp_path)
    sent = []

    class FixedDatetime(cli.datetime):
        @classmethod
        def now(cls, tz=None):
            return kst_datetime("2026-05-16", "10:00")

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def send_message(self, text: str, reply_markup=None) -> None:
            sent.append((text, reply_markup))

    monkeypatch.setattr(cli, "datetime", FixedDatetime)
    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert cli.run_once_cmd(settings, dry_run=False) == 0
    assert len(sent) == 1
    button = sent[0][1]["inline_keyboard"][0][0]
    assert button["text"] == "확인했음"
    assert button["callback_data"].startswith("interact:i-202605161000-")
    assert button["callback_data"].endswith(":checked")


def test_run_once_sends_toothbrush_with_replaced_button(tmp_path, monkeypatch) -> None:
    settings = make_settings(tmp_path)
    sent = []

    class FixedDatetime(cli.datetime):
        @classmethod
        def now(cls, tz=None):
            return kst_datetime("2026-05-29", "21:30")

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def send_message(self, text: str, reply_markup=None) -> None:
            sent.append((text, reply_markup))

    monkeypatch.setattr(cli, "datetime", FixedDatetime)
    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert cli.run_once_cmd(settings, dry_run=False) == 0

    assert len(sent) == 1
    assert "칫솔 교체" in sent[0][0]
    assert sent[0][1]["inline_keyboard"][0][0]["text"] == "교체했음"
    assert sent[0][1]["inline_keyboard"][0][0]["callback_data"].endswith(":done")
    assert sent[0][1]["inline_keyboard"][0][1]["text"] == "나중에"


def test_run_once_sends_eyebrows_with_grooming_button(tmp_path, monkeypatch) -> None:
    settings = make_settings(tmp_path)
    sent = []

    class FixedDatetime(cli.datetime):
        @classmethod
        def now(cls, tz=None):
            return kst_datetime("2026-05-22", "20:40")

    class FakeTelegramClient:
        def __init__(self, token: str, chat_id: str) -> None:
            self.token = token
            self.chat_id = chat_id

        def send_message(self, text: str, reply_markup=None) -> None:
            sent.append((text, reply_markup))

    monkeypatch.setattr(cli, "datetime", FixedDatetime)
    monkeypatch.setattr(cli, "TelegramClient", FakeTelegramClient)

    assert cli.run_once_cmd(settings, dry_run=False) == 0

    assert len(sent) == 1
    assert "눈썹 정리" in sent[0][0]
    assert sent[0][1]["inline_keyboard"][0][0]["text"] == "정리했음"
    assert sent[0][1]["inline_keyboard"][0][0]["callback_data"].endswith(":done")
    assert sent[0][1]["inline_keyboard"][0][1]["text"] == "나중에"


def test_interaction_callback_data_stays_compact_for_long_custom_reminder_id() -> None:
    reminder = cli.Reminder(
        reminder_id="very-long-custom-reminder-id-that-would-overflow-telegram-callback-data-without-hashing",
        scheduled_at=kst_datetime("2026-06-20", "09:30"),
        title="긴 커스텀 알림",
        message="긴 커스텀 알림",
    )

    keyboard = cli.interaction_keyboard(reminder)
    for button in keyboard["inline_keyboard"][0]:
        assert len(button["callback_data"].encode("utf-8")) <= 64


def test_upcoming_reminders_lists_distributed_defaults() -> None:
    config = tomllib.loads(default_reminders_toml())
    reminders = cli.upcoming_reminders(kst_datetime("2026-05-16", "09:00"), config, 21)

    scheduled = [(reminder.title, reminder.scheduled_at.isoformat()) for reminder in reminders]
    assert ("맥북 상태점검", "2026-05-16T10:00:00+09:00") in scheduled
    assert ("주말 청소", "2026-05-16T14:00:00+09:00") in scheduled
    assert ("손톱 관리", "2026-05-20T21:00:00+09:00") in scheduled
    assert ("코털 정리", "2026-05-22T20:30:00+09:00") in scheduled
    assert ("눈썹 정리", "2026-05-22T20:40:00+09:00") in scheduled
    assert ("귀지 정리", "2026-05-25T21:00:00+09:00") in scheduled
    assert ("칫솔 교체", "2026-05-29T21:30:00+09:00") in scheduled
    assert ("화장실 청소", "2026-05-31T10:30:00+09:00") in scheduled
