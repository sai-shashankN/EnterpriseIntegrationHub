"""Add reporting views and escalation status.

Revision ID: 20260406_0002
Revises: 20260406_0001
Create Date: 2026-04-06 09:15:00
"""

from __future__ import annotations

from alembic import op


revision = "20260406_0002"
down_revision = "20260406_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ALTER TYPE ... ADD VALUE must be committed before the new value can
    # be referenced by other statements in PostgreSQL.
    op.execute("COMMIT")
    op.execute("ALTER TYPE ticket_status ADD VALUE IF NOT EXISTS 'escalated'")
    op.execute("BEGIN")

    op.execute(
        """
        CREATE OR REPLACE VIEW v_ticket_summary AS
        WITH latest_classification AS (
            SELECT DISTINCT ON (ticket_id)
                ticket_id,
                confidence
            FROM ai_decision
            WHERE decision_type = 'classification'
            ORDER BY ticket_id, created_at DESC
        ),
        event_counts AS (
            SELECT
                ticket_id,
                COUNT(*) AS event_count
            FROM ticket_event
            GROUP BY ticket_id
        )
        SELECT
            t.id AS ticket_id,
            t.title,
            t.category,
            t.priority,
            t.status,
            t.assigned_team,
            t.assigned_module,
            t.created_at,
            t.resolved_at,
            t.closed_at,
            sd.response_due_at,
            sd.resolution_due_at,
            COALESCE(sd.response_breached_at IS NOT NULL, FALSE) AS response_breached,
            COALESCE(sd.resolution_breached_at IS NOT NULL, FALSE) AS resolution_breached,
            CASE
                WHEN t.first_response_at IS NOT NULL THEN EXTRACT(EPOCH FROM (t.first_response_at - t.created_at)) / 60.0
                ELSE NULL
            END AS time_to_first_response_minutes,
            CASE
                WHEN t.resolved_at IS NOT NULL THEN EXTRACT(EPOCH FROM (t.resolved_at - t.created_at)) / 60.0
                ELSE NULL
            END AS time_to_resolution_minutes,
            t.classification_source,
            lc.confidence AS ai_confidence,
            COALESCE(ec.event_count, 0) AS event_count
        FROM ticket AS t
        LEFT JOIN sla_deadline AS sd
            ON sd.ticket_id = t.id
        LEFT JOIN latest_classification AS lc
            ON lc.ticket_id = t.id
        LEFT JOIN event_counts AS ec
            ON ec.ticket_id = t.id
        """
    )

    op.execute(
        """
        CREATE OR REPLACE VIEW v_sla_metrics AS
        SELECT
            priority,
            COUNT(*) AS total_tickets,
            COUNT(*) FILTER (WHERE response_breached) AS response_breached_count,
            COUNT(*) FILTER (WHERE resolution_breached) AS resolution_breached_count,
            ROUND(AVG(time_to_first_response_minutes)::numeric, 2) AS avg_response_minutes,
            ROUND(AVG(time_to_resolution_minutes)::numeric, 2) AS avg_resolution_minutes,
            ROUND(
                100.0 * COUNT(*) FILTER (WHERE NOT response_breached) / NULLIF(COUNT(*), 0),
                2
            ) AS response_attainment_pct,
            ROUND(
                100.0 * COUNT(*) FILTER (WHERE NOT resolution_breached) / NULLIF(COUNT(*), 0),
                2
            ) AS resolution_attainment_pct
        FROM v_ticket_summary
        GROUP BY priority
        """
    )

    op.execute(
        """
        CREATE OR REPLACE VIEW v_team_performance AS
        SELECT
            assigned_team,
            COUNT(*) AS total_tickets,
            COUNT(*) FILTER (WHERE status NOT IN ('resolved', 'closed')) AS open_tickets,
            COUNT(*) FILTER (WHERE status IN ('resolved', 'closed')) AS resolved_tickets,
            COUNT(*) FILTER (WHERE status IN ('escalated', 'manual_review')) AS escalated_tickets,
            ROUND(AVG(time_to_resolution_minutes)::numeric, 2) AS avg_resolution_minutes,
            ROUND(
                100.0 * COUNT(*) FILTER (WHERE NOT response_breached AND NOT resolution_breached) / NULLIF(COUNT(*), 0),
                2
            ) AS sla_attainment_pct
        FROM v_ticket_summary
        GROUP BY assigned_team
        """
    )

    op.execute(
        """
        CREATE OR REPLACE VIEW v_intake_volume AS
        SELECT
            DATE_TRUNC('day', created_at)::date AS date,
            source_system,
            category,
            priority,
            COUNT(*) AS ticket_count
        FROM ticket
        GROUP BY DATE_TRUNC('day', created_at)::date, source_system, category, priority
        """
    )

    op.execute(
        """
        CREATE OR REPLACE VIEW v_module_health AS
        SELECT
            module,
            COUNT(*) AS total_executions,
            COUNT(*) FILTER (WHERE status = 'completed') AS completed,
            COUNT(*) FILTER (WHERE status = 'failed') AS failed,
            ROUND(AVG(duration_ms)::numeric, 2) AS avg_duration_ms,
            ROUND(
                100.0 * COUNT(*) FILTER (WHERE status = 'failed') / NULLIF(COUNT(*), 0),
                2
            ) AS failure_rate_pct
        FROM module_execution
        GROUP BY module
        """
    )

    op.execute(
        """
        CREATE OR REPLACE VIEW v_classification_quality AS
        WITH latest_classification AS (
            SELECT DISTINCT ON (ticket_id)
                ticket_id,
                confidence
            FROM ai_decision
            WHERE decision_type = 'classification'
            ORDER BY ticket_id, created_at DESC
        )
        SELECT
            t.classification_source,
            COUNT(*) AS total,
            COUNT(*) FILTER (WHERE t.manual_override) AS manual_override_count,
            ROUND(
                100.0 * COUNT(*) FILTER (WHERE t.manual_override) / NULLIF(COUNT(*), 0),
                2
            ) AS manual_override_rate,
            ROUND(AVG(lc.confidence)::numeric, 2) AS avg_ai_confidence
        FROM ticket AS t
        LEFT JOIN latest_classification AS lc
            ON lc.ticket_id = t.id
            AND t.classification_source = 'ai'
        GROUP BY t.classification_source
        """
    )


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS v_classification_quality")
    op.execute("DROP VIEW IF EXISTS v_module_health")
    op.execute("DROP VIEW IF EXISTS v_intake_volume")
    op.execute("DROP VIEW IF EXISTS v_team_performance")
    op.execute("DROP VIEW IF EXISTS v_sla_metrics")
    op.execute("DROP VIEW IF EXISTS v_ticket_summary")
