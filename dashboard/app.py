from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import psycopg2
import streamlit as st
import streamlit.components.v1 as components


st.set_page_config(page_title="Enterprise Integration Hub", layout="wide")

PAGE_NAMES = (
    "Overview",
    "SLA Performance",
    "Team Performance",
    "Module Health",
    "Classification Quality",
    "Ticket Explorer",
)


def main() -> None:
    st.title("Enterprise Integration Hub")
    load_project_env()
    db_url = os.getenv("DASHBOARD_DB_URL")
    if not db_url:
        st.error("Set DASHBOARD_DB_URL to load the dashboard.")
        return

    with st.sidebar:
        st.header("Navigation")
        page = st.radio("Page", PAGE_NAMES, index=0)
        refresh_label = st.selectbox("Auto-refresh", ("off", "30s", "60s"), index=0)
        _apply_auto_refresh(refresh_label)

    try:
        if page == "Overview":
            render_overview(db_url)
        elif page == "SLA Performance":
            render_sla_performance(db_url)
        elif page == "Team Performance":
            render_team_performance(db_url)
        elif page == "Module Health":
            render_module_health(db_url)
        elif page == "Classification Quality":
            render_classification_quality(db_url)
        else:
            render_ticket_explorer(db_url)
    except Exception as exc:  # pragma: no cover - Streamlit runtime path
        st.exception(exc)


def load_project_env() -> None:
    env_path = Path(__file__).resolve().parents[1] / ".env"
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def render_overview(db_url: str) -> None:
    open_count = scalar_query(
        db_url,
        "SELECT COUNT(*) FROM ticket WHERE status NOT IN ('resolved', 'closed')",
    )
    status_df = query_df(db_url, "SELECT status, COUNT(*) AS tickets FROM ticket GROUP BY status ORDER BY tickets DESC")
    priority_df = query_df(
        db_url,
        "SELECT priority, COUNT(*) AS tickets FROM ticket GROUP BY priority ORDER BY priority",
    )
    intake_df = query_df(
        db_url,
        "SELECT date, source_system, category, priority, ticket_count FROM v_intake_volume ORDER BY date ASC",
    )

    metric_col, summary_col = st.columns((1, 2))
    with metric_col:
        st.metric("Open Tickets", int(open_count or 0))
    with summary_col:
        st.dataframe(status_df, use_container_width=True, hide_index=True)

    chart_col1, chart_col2 = st.columns(2)
    with chart_col1:
        if not status_df.empty:
            st.plotly_chart(
                px.bar(status_df, x="status", y="tickets", title="Tickets by Status"),
                use_container_width=True,
            )
    with chart_col2:
        if not priority_df.empty:
            st.plotly_chart(
                px.pie(priority_df, names="priority", values="tickets", title="Tickets by Priority"),
                use_container_width=True,
            )

    if not intake_df.empty:
        intake_df["date"] = pd.to_datetime(intake_df["date"])
        intake_line = (
            intake_df.groupby("date", as_index=False)["ticket_count"]
            .sum()
            .sort_values("date")
        )
        st.plotly_chart(
            px.line(intake_line, x="date", y="ticket_count", title="Intake Volume Over Time"),
            use_container_width=True,
        )


def render_sla_performance(db_url: str) -> None:
    metrics_df = query_df(db_url, "SELECT * FROM v_sla_metrics ORDER BY priority")
    breached_df = query_df(
        db_url,
        """
        SELECT *
        FROM v_ticket_summary
        WHERE response_breached OR resolution_breached
        ORDER BY created_at DESC
        """
    )

    st.subheader("SLA Attainment by Priority")
    st.dataframe(metrics_df, use_container_width=True, hide_index=True)

    response_pct = float(metrics_df["response_attainment_pct"].mean()) if not metrics_df.empty else 0.0
    resolution_pct = float(metrics_df["resolution_attainment_pct"].mean()) if not metrics_df.empty else 0.0

    gauge_col1, gauge_col2 = st.columns(2)
    with gauge_col1:
        st.plotly_chart(build_gauge("Response Attainment %", response_pct), use_container_width=True)
    with gauge_col2:
        st.plotly_chart(build_gauge("Resolution Attainment %", resolution_pct), use_container_width=True)

    st.subheader("Breached Tickets")
    st.dataframe(breached_df, use_container_width=True, hide_index=True)


def render_team_performance(db_url: str) -> None:
    team_df = query_df(db_url, "SELECT * FROM v_team_performance ORDER BY assigned_team")

    st.subheader("Performance by Team")
    st.dataframe(team_df, use_container_width=True, hide_index=True)

    if not team_df.empty:
        chart_col1, chart_col2 = st.columns(2)
        with chart_col1:
            comparison_df = team_df.melt(
                id_vars=["assigned_team"],
                value_vars=["open_tickets", "resolved_tickets"],
                var_name="metric",
                value_name="tickets",
            )
            st.plotly_chart(
                px.bar(
                    comparison_df,
                    x="assigned_team",
                    y="tickets",
                    color="metric",
                    barmode="group",
                    title="Open vs Resolved by Team",
                ),
                use_container_width=True,
            )
        with chart_col2:
            st.plotly_chart(
                px.bar(
                    team_df,
                    x="assigned_team",
                    y="avg_resolution_minutes",
                    title="Average Resolution Time by Team",
                ),
                use_container_width=True,
            )


def render_module_health(db_url: str) -> None:
    module_df = query_df(db_url, "SELECT * FROM v_module_health ORDER BY module")
    st.subheader("Module Execution Stats")
    st.dataframe(module_df, use_container_width=True, hide_index=True)

    if not module_df.empty:
        chart_col1, chart_col2 = st.columns(2)
        with chart_col1:
            st.plotly_chart(
                px.bar(module_df, x="module", y="failure_rate_pct", title="Failure Rate by Module"),
                use_container_width=True,
            )
        with chart_col2:
            st.plotly_chart(
                px.bar(module_df, x="module", y="avg_duration_ms", title="Average Duration by Module"),
                use_container_width=True,
            )


def render_classification_quality(db_url: str) -> None:
    quality_df = query_df(db_url, "SELECT * FROM v_classification_quality ORDER BY classification_source")
    confidence_df = query_df(
        db_url,
        """
        SELECT confidence
        FROM ai_decision
        WHERE decision_type = 'classification'
          AND confidence IS NOT NULL
        ORDER BY created_at DESC
        """
    )

    st.subheader("Classification Source Distribution")
    if not quality_df.empty:
        chart_col1, metric_col = st.columns((2, 1))
        with chart_col1:
            st.plotly_chart(
                px.pie(
                    quality_df,
                    names="classification_source",
                    values="total",
                    title="Classification Source Distribution",
                ),
                use_container_width=True,
            )
        with metric_col:
            total = float(quality_df["total"].sum()) if not quality_df.empty else 0.0
            overrides = float(quality_df["manual_override_count"].sum()) if not quality_df.empty else 0.0
            override_rate = (overrides / total * 100.0) if total else 0.0
            st.metric("Manual Override Rate", f"{override_rate:.2f}%")

    if not confidence_df.empty:
        st.plotly_chart(
            px.histogram(confidence_df, x="confidence", nbins=10, title="AI Confidence Distribution"),
            use_container_width=True,
        )
    st.dataframe(quality_df, use_container_width=True, hide_index=True)


def render_ticket_explorer(db_url: str) -> None:
    st.subheader("Ticket Explorer")

    filter_options = query_df(
        db_url,
        """
        SELECT
            ARRAY_AGG(DISTINCT status) AS statuses,
            ARRAY_AGG(DISTINCT priority) AS priorities,
            ARRAY_AGG(DISTINCT assigned_team) AS teams,
            ARRAY_AGG(DISTINCT category) AS categories
        FROM v_ticket_summary
        """
    )

    filters = filter_options.iloc[0] if not filter_options.empty else {}
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        status_filter = st.selectbox("Status", ["all", *sorted(_clean_options(filters.get("statuses")))])
    with col2:
        priority_filter = st.selectbox("Priority", ["all", *sorted(_clean_options(filters.get("priorities")))])
    with col3:
        team_filter = st.selectbox("Team", ["all", *sorted(_clean_options(filters.get("teams")))])
    with col4:
        category_filter = st.selectbox("Category", ["all", *sorted(_clean_options(filters.get("categories")))])

    search_text = st.text_input("Search tickets", placeholder="Title or category")
    date_range = st.date_input("Created date range", value=[])

    where_clauses: list[str] = []
    params: list[object] = []
    if status_filter != "all":
        where_clauses.append("status = %s")
        params.append(status_filter)
    if priority_filter != "all":
        where_clauses.append("priority = %s")
        params.append(priority_filter)
    if team_filter != "all":
        where_clauses.append("assigned_team = %s")
        params.append(team_filter)
    if category_filter != "all":
        where_clauses.append("category = %s")
        params.append(category_filter)
    if search_text.strip():
        where_clauses.append("(title ILIKE %s OR category ILIKE %s)")
        pattern = f"%{search_text.strip()}%"
        params.extend([pattern, pattern])
    if len(date_range) == 2:
        where_clauses.append("DATE(created_at) BETWEEN %s AND %s")
        params.extend(date_range)

    query = "SELECT * FROM v_ticket_summary"
    if where_clauses:
        query += " WHERE " + " AND ".join(where_clauses)
    query += " ORDER BY created_at DESC"

    tickets_df = query_df(db_url, query, params)
    st.dataframe(tickets_df, use_container_width=True, hide_index=True)

    if tickets_df.empty:
        return

    ticket_options = tickets_df["ticket_id"].astype(str).tolist()
    selected_ticket_id = st.selectbox("Ticket details", ticket_options)

    detail_df = query_df(
        db_url,
        """
        SELECT *
        FROM ticket
        WHERE id = %s
        """,
        [selected_ticket_id],
    )
    events_df = query_df(
        db_url,
        """
        SELECT event_type, actor_type, actor_id, message, payload_json, created_at
        FROM ticket_event
        WHERE ticket_id = %s
        ORDER BY created_at ASC
        """,
        [selected_ticket_id],
    )

    if not detail_df.empty:
        st.markdown("### Ticket Details")
        st.json(detail_df.iloc[0].dropna().to_dict())
    st.markdown("### Event History")
    st.dataframe(events_df, use_container_width=True, hide_index=True)


def scalar_query(db_url: str, query: str, params: Sequence[object] | None = None) -> object:
    with psycopg2.connect(db_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(query, params)
            row = cursor.fetchone()
    return row[0] if row else None


def query_df(db_url: str, query: str, params: Sequence[object] | None = None) -> pd.DataFrame:
    with psycopg2.connect(db_url) as connection:
        return pd.read_sql_query(query, connection, params=params)


def build_gauge(title: str, value: float) -> go.Figure:
    figure = go.Figure(
        go.Indicator(
            mode="gauge+number",
            value=value,
            title={"text": title},
            gauge={
                "axis": {"range": [0, 100]},
                "bar": {"color": "#1f77b4"},
                "steps": [
                    {"range": [0, 70], "color": "#f8d7da"},
                    {"range": [70, 90], "color": "#fff3cd"},
                    {"range": [90, 100], "color": "#d4edda"},
                ],
            },
        )
    )
    figure.update_layout(height=300, margin=dict(l=20, r=20, t=40, b=20))
    return figure


def _apply_auto_refresh(refresh_label: str) -> None:
    refresh_seconds = {"off": 0, "30s": 30, "60s": 60}[refresh_label]
    if refresh_seconds <= 0:
        return
    components.html(
        f"""
        <script>
        window.setTimeout(function() {{
            window.parent.location.reload();
        }}, {refresh_seconds * 1000});
        </script>
        """,
        height=0,
    )


def _clean_options(values: object) -> list[str]:
    if values is None:
        return []
    if isinstance(values, list):
        return [str(value) for value in values if value not in {None, ""}]
    return []


main()
