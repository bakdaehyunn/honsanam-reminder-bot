import tomllib

from life_reminder import cli
from life_reminder.config import default_reminders_toml
from life_reminder.fixed_reminders import (
    FIXED_REMINDERS,
    FixedReminderSpec,
    default_reminder_sections,
    fixed_reminder_ids,
    fixed_update_fields,
    get_fixed_spec,
)
from life_reminder.rules import kst_datetime
from life_reminder.schema import FIXED_IDS, FIXED_UPDATE_FIELDS


EXPECTED_FIXED_IDS = {
    "haircut",
    "fingernails",
    "toenails",
    "nose-hair",
    "eyebrows",
    "earwax",
    "toothbrush",
    "trash",
    "mac-status",
    "weekend-cleaning",
    "bedding-wash",
    "bathroom-cleaning",
}


def test_fixed_reminder_registry_contains_all_builtin_reminders() -> None:
    assert fixed_reminder_ids() == EXPECTED_FIXED_IDS
    assert all(isinstance(spec, FixedReminderSpec) for spec in FIXED_REMINDERS.values())
    assert get_fixed_spec("haircut").requires_confirmation is True
    assert get_fixed_spec("haircut").confirmation_prompt == "미용실 예약했나요?"


def test_schema_fixed_metadata_is_derived_from_registry() -> None:
    assert FIXED_IDS == fixed_reminder_ids()
    assert FIXED_UPDATE_FIELDS == fixed_update_fields()


def test_default_reminders_toml_includes_registry_sections() -> None:
    config = tomllib.loads(default_reminders_toml())
    section_names = {section for section, _values in default_reminder_sections()}

    assert section_names <= set(config)
    assert config["haircut"]["confirmation_prompt"] == get_fixed_spec("haircut").confirmation_prompt
    assert config["trash"]["note"] == get_fixed_spec("trash").default_note
    assert config["toothbrush"]["note"] == get_fixed_spec("toothbrush").default_note


def test_cli_interaction_labels_use_registry() -> None:
    reminder = cli.Reminder(
        reminder_id="toothbrush-2026-05-29",
        scheduled_at=kst_datetime("2026-05-29", "21:30"),
        title="칫솔 교체",
        message="칫솔 교체",
    )

    assert cli.interaction_labels_for_reminder(reminder) == list(get_fixed_spec("toothbrush").interaction_labels)
