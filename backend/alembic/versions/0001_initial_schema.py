"""Initial NOVA schema

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-11-30 12:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("hashed_password", sa.String(), nullable=False),
        sa.Column("role", sa.Enum("ADMIN", "VIEWER", name="userrole"), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_users_id"), "users", ["id"], unique=False)
    op.create_index(op.f("ix_users_username"), "users", ["username"], unique=True)
    op.create_index(op.f("ix_users_email"), "users", ["email"], unique=True)

    op.create_table(
        "devices",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("host", sa.String(), nullable=False),
        sa.Column("device_type", sa.Enum("MIKROTIK", "SNMP", name="devicetype"), nullable=False),
        sa.Column("port", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(), nullable=True),
        sa.Column("password", sa.String(), nullable=True),
        sa.Column("snmp_community", sa.String(), nullable=True),
        sa.Column("snmp_version", sa.String(), nullable=True),
        sa.Column("poll_interval", sa.Integer(), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("group", sa.String(), nullable=True),
        sa.Column("location", sa.String(), nullable=True),
        sa.Column("status", sa.Enum("ONLINE", "OFFLINE", "WARNING", "CRITICAL", name="devicestatus"), nullable=False),
        sa.Column("last_seen", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_snoozed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("snooze_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("snooze_reason", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_devices_id"), "devices", ["id"], unique=False)
    op.create_index(op.f("ix_devices_name"), "devices", ["name"], unique=False)

    op.create_table(
        "topology_layouts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("nodes", sa.JSON(), nullable=False),
        sa.Column("edges", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_topology_layouts_id"), "topology_layouts", ["id"], unique=False)
    op.create_index(op.f("ix_topology_layouts_name"), "topology_layouts", ["name"], unique=True)

    op.create_table(
        "alert_rules",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("device_id", sa.Integer(), nullable=True),
        sa.Column("metric_name", sa.String(), nullable=False),
        sa.Column("condition", sa.String(), nullable=False),
        sa.Column("warning_threshold", sa.Float(), nullable=False),
        sa.Column("critical_threshold", sa.Float(), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_alert_rules_id"), "alert_rules", ["id"], unique=False)

    op.create_table(
        "alerts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("device_id", sa.Integer(), nullable=False),
        sa.Column("alert_rule_id", sa.Integer(), nullable=True),
        sa.Column("severity", sa.Enum("INFO", "WARNING", "CRITICAL", name="alertseverity"), nullable=False),
        sa.Column("metric_name", sa.String(), nullable=False),
        sa.Column("metric_value", sa.Float(), nullable=False),
        sa.Column("threshold_value", sa.Float(), nullable=True),
        sa.Column("message", sa.String(), nullable=False),
        sa.Column("is_acknowledged", sa.Boolean(), nullable=False),
        sa.Column("is_resolved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("acknowledged_by", sa.Integer(), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["acknowledged_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["alert_rule_id"], ["alert_rules.id"]),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_alerts_id"), "alerts", ["id"], unique=False)
    op.create_index(op.f("ix_alerts_is_resolved"), "alerts", ["is_resolved"], unique=False)

    op.create_table(
        "remediation_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("device_id", sa.Integer(), nullable=False),
        sa.Column(
            "action_type",
            sa.Enum("FLUSH_DNS", "RESTART_INTERFACE", "RUN_DIAGNOSTICS", "ACKNOWLEDGE", name="remediationactiontype"),
            nullable=False,
        ),
        sa.Column("target", sa.String(), nullable=False),
        sa.Column("trigger_channel", sa.Enum("TELEGRAM", "DASHBOARD", name="remediationchannel"), nullable=False),
        sa.Column("executed_by", sa.String(), nullable=False),
        sa.Column("status", sa.Enum("SUCCESS", "FAILED", "PENDING", name="remediationstatus"), nullable=False),
        sa.Column("output_details", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_remediation_logs_id"), "remediation_logs", ["id"], unique=False)

    op.create_table(
        "syslog_messages",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("device_id", sa.Integer(), nullable=True),
        sa.Column("host", sa.String(), nullable=False),
        sa.Column("facility", sa.String(), nullable=False),
        sa.Column("severity", sa.String(), nullable=False),
        sa.Column("topic", sa.String(), nullable=True),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_syslog_messages_id"), "syslog_messages", ["id"], unique=False)
    op.create_index(op.f("ix_syslog_messages_device_id"), "syslog_messages", ["device_id"], unique=False)
    op.create_index(op.f("ix_syslog_messages_host"), "syslog_messages", ["host"], unique=False)
    op.create_index(op.f("ix_syslog_messages_severity"), "syslog_messages", ["severity"], unique=False)
    op.create_index(op.f("ix_syslog_messages_topic"), "syslog_messages", ["topic"], unique=False)
    op.create_index(op.f("ix_syslog_messages_timestamp"), "syslog_messages", ["timestamp"], unique=False)
    op.create_index(op.f("ix_syslog_messages_created_at"), "syslog_messages", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_syslog_messages_created_at"), table_name="syslog_messages")
    op.drop_index(op.f("ix_syslog_messages_timestamp"), table_name="syslog_messages")
    op.drop_index(op.f("ix_syslog_messages_topic"), table_name="syslog_messages")
    op.drop_index(op.f("ix_syslog_messages_severity"), table_name="syslog_messages")
    op.drop_index(op.f("ix_syslog_messages_host"), table_name="syslog_messages")
    op.drop_index(op.f("ix_syslog_messages_device_id"), table_name="syslog_messages")
    op.drop_index(op.f("ix_syslog_messages_id"), table_name="syslog_messages")
    op.drop_table("syslog_messages")

    op.drop_index(op.f("ix_remediation_logs_id"), table_name="remediation_logs")
    op.drop_table("remediation_logs")

    op.drop_index(op.f("ix_alerts_is_resolved"), table_name="alerts")
    op.drop_index(op.f("ix_alerts_id"), table_name="alerts")
    op.drop_table("alerts")

    op.drop_index(op.f("ix_alert_rules_id"), table_name="alert_rules")
    op.drop_table("alert_rules")

    op.drop_index(op.f("ix_topology_layouts_name"), table_name="topology_layouts")
    op.drop_index(op.f("ix_topology_layouts_id"), table_name="topology_layouts")
    op.drop_table("topology_layouts")

    op.drop_index(op.f("ix_devices_name"), table_name="devices")
    op.drop_index(op.f("ix_devices_id"), table_name="devices")
    op.drop_table("devices")

    op.drop_index(op.f("ix_users_email"), table_name="users")
    op.drop_index(op.f("ix_users_username"), table_name="users")
    op.drop_index(op.f("ix_users_id"), table_name="users")
    op.drop_table("users")
