"""Offline regression checks for critical safeguards in the JCFC app.

These tests intentionally validate source-level contracts without requiring
production credentials or a live PostgreSQL/Google Calendar account.
"""
from pathlib import Path
import ast
import jinja2

ROOT = Path(__file__).resolve().parents[1]


def test_python_compiles():
    for path in (ROOT / "app.py", ROOT / "gunicorn.conf.py"):
        ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def test_templates_parse():
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(ROOT / "templates")))
    for path in (ROOT / "templates").glob("*.html"):
        env.get_template(path.name)


def test_shared_class_and_delete_controls_exist():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert 'def add_student_to_shared_class(class_id):' in source
    assert 'def delete_class(class_id):' in source
    assert 'Se eliminó esta clase del alumno. La sesión compartida del otro alumno se conservó.' in source
    assert 'if delete:' in source
    assert 'DELETE", f"/calendars/{quote(calendar_id,safe=\'\')}/events/' in source


def test_payment_delete_has_history_guards():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert 'def delete_payment(payment_id):' in source
    assert 'recovery_payment_id=%s LIMIT 1' in source
    assert "status IN ('attended','absent') LIMIT 1" in source
    assert 'c.rollback(); app.logger.exception("Payment deletion failed' in source


def test_agenda_full_is_only_reopened_by_explicit_action():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert 'if action == "set_full":' in source
    assert 'if action == "open":' in source
    assert 'Do not clear the manually selected "agenda llena" state' in source


def test_bulk_calendar_enqueue_deduplicates_shared_sessions():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    helper = source.split("def enqueue_google_calendar_sync", 1)[1].split("def sync_class_to_google", 1)[0]
    assert "seen_groups" in helper
    assert "if group_id in seen_groups:" in helper


def test_new_booking_prompts_for_shared_session_and_can_decline():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    template = (ROOT / "templates" / "new_class.html").read_text(encoding="utf-8")
    assert 'def class_schedule_matches():' in source
    assert 'share_existing = form.get("share_existing", "no") == "yes"' in source
    assert '¿Deseas compartir la sesión?' in template
    assert "se agendará por separado" in template


def test_legacy_class_merge_preserves_records_and_checks_duplicates():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    template = (ROOT / "templates" / "edit_class.html").read_text(encoding="utf-8")
    assert 'def merge_legacy_class(class_id):' in source
    assert 'No se modificó nada.' in source
    assert 'Unir sesiones seleccionadas' in template


def test_agenda_full_uses_global_persistent_state():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "WHERE month='global' AND turn=%s" in source
    assert "VALUES('global',%s,TRUE)" in source
    assert "VALUES('global',%s,FALSE)" in source


def test_regular_payment_amount_rate_must_match_class_count():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "expected_sessions = int((amount + 1e-7) // applied_tariff)" in source
    assert "El monto y la tarifa cubren" in source


def test_bulk_future_shared_merge_route_and_ui_exist():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    template = (ROOT / "templates" / "edit_class.html").read_text(encoding="utf-8")
    assert 'def merge_future_shared_classes(class_id):' in source
    assert 'a.date >= %s' in source
    # Shared-session matching is based on exact date/time and selected students;
    # mode/place are intentionally not hard filters because legacy records may
    # have incomplete or differently normalized values.
    assert 'b.date=a.date AND b.time=a.time' in source
    assert 'a.mode IS NOT DISTINCT FROM b.mode' not in source
    assert 'a.place IS NOT DISTINCT FROM b.place' not in source
    assert 'FOR UPDATE OF a,b' in source
    assert 'Unir clases futuras coincidentes' in template
    assert 'No se modificó nada.' in source


def test_attendance_has_attended_and_absent_states():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    dashboard = (ROOT / "templates" / "dashboard.html").read_text(encoding="utf-8")
    detail = (ROOT / "templates" / "student_detail.html").read_text(encoding="utf-8")
    assert '"absent": "No asistió"' in source
    assert '"attended", "absent"' in source
    assert 'value="absent"' in dashboard
    assert 'value="absent"' in detail
    assert "status IN ('attended','absent')" in source


def test_parent_rebooking_only_shows_rules_and_whatsapp_no_self_booking():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    template = (ROOT / "templates" / "reschedule.html").read_text(encoding="utf-8")
    route = source.split('@app.route("/alumno/clase/<int:class_id>/reprogramar"', 1)[1].split('@app.route("/entrenador/clase/<int:class_id>/reprogramar"', 1)[0]
    assert "whatsapp_url = f\"https://wa.me/{COACH_WHATSAPP}?text={quote(message)}\"" in route
    assert "return render_template(\"reschedule.html\", current=current, slots=[], coach_mode=False" in route
    assert "c.execute(\"UPDATE classes" not in route
    assert "INSERT INTO coach_notifications" not in route
    assert "Todas las reprogramaciones deben tratar de realizarse" in template
    assert "dentro del mismo mes" in template
    assert "Si no hay disponibilidad, la clase se pierde" in template
    assert "Importante:</b> Las reprogramaciones no son automáticas" in template
    assert "primera reprogramación pasa al mes siguiente" not in route
    assert "dentro del mismo mes" in route
    assert "la clase será reprogramada" in template
    assert "no puede volver a reprogramarse" in template
    assert "Coordinar con Coach Juan Carlos por WhatsApp" in template
    assert "Confirmar nueva fecha" not in template


def test_attendance_selectors_expose_exactly_four_states():
    for name in ("dashboard.html", "student_detail.html"):
        source = (ROOT / "templates" / name).read_text(encoding="utf-8")
        assert 'option value="scheduled"' in source
        assert 'option value="attended"' in source
        assert 'option value="absent"' in source
        assert 'option value="rescheduled"' in source
        assert 'option value="postponed"' not in source
        assert 'option value="cancelled"' not in source
    app = (ROOT / "app.py").read_text(encoding="utf-8")
    assert 'allowed={"scheduled","attended","absent","rescheduled"}' in app


def test_whatsapp_coach_number_is_configured():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert 'COACH_WHATSAPP = "51993757225"' in source


def test_edit_class_merge_candidate_query_casts_optional_session_group_parameters():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "CAST(%s AS text) IS NULL OR CAST(cl.session_group_id AS text) IS DISTINCT FROM CAST(%s AS text)" in source


def test_google_oauth_refresh_errors_are_diagnosable_without_logging_secrets():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "Google OAuth token refresh rejected: http_status=%s provider_error=%s" in source
    assert 'provider_error == "invalid_grant"' in source
    assert 'provider_error == "invalid_client"' in source
    assert "client_secret" not in source.split('app.logger.error("Google OAuth token refresh rejected:', 1)[1].split("if provider_error", 1)[0]



def test_regular_payment_capacity_repairs_underreported_sessions_from_individual_rate():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    helper_node = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "_payment_session_capacity")
    namespace = {}
    exec(compile(ast.Module(body=[helper_node], type_ignores=[]), "app.py", "exec"), namespace)
    capacity = namespace["_payment_session_capacity"]
    payment = {"payment_type": "regular", "amount": 420, "sessions_total": 6, "applied_tariff": 60}
    assert capacity(payment, tariff=55, break_tariff=60) == 7
    # If the old payment tariff is absent or inconsistent, use the student's
    # own break tariff; do not impose a universal rate on all students.
    payment["applied_tariff"] = None
    assert capacity(payment, tariff=55, break_tariff=60) == 7
    # Package payments keep their explicit package session count.
    package = {"payment_type": "package_8", "amount": 420, "sessions_total": 8}
    assert capacity(package, tariff=60, break_tariff=60) == 8


def test_google_oauth_callback_does_not_sync_all_classes_inline():
    from pathlib import Path
    source = Path(__file__).resolve().parents[1].joinpath("app.py").read_text(encoding="utf-8")
    callback = source.split('@app.route("/oauth/google/callback")', 1)[1].split('@app.route("/entrenador/google-calendar/desconectar"', 1)[0]
    assert "for item in ids" not in callback
    assert "sync_class_to_google(item[\"id\"])" not in callback
    assert "Google Calendar quedó autorizado" in callback


def test_calendar_sync_uses_internal_daemon_without_render_cron():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    worker = (ROOT / "google_calendar_worker.py").read_text(encoding="utf-8")
    assert "_start_calendar_sync_daemon()" in source
    assert "threading.Thread" in worker
    assert "FOR UPDATE SKIP LOCKED" in worker
    assert "google_calendar_sync_queue" in worker


def test_bulk_calendar_button_only_enqueues_and_never_calls_google_inline():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    route = source.split('@app.route("/entrenador/google-calendar/sincronizar"', 1)[1].split('@app.route("/entrenador/google-calendar")', 1)[0]
    assert "enqueue_google_calendar_sync(c" in route
    assert "sync_class_to_google(" not in route
    assert "Se pusieron {queued} sesión(es) en cola" in route


def test_enqueue_marks_individual_and_shared_classes_pending():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    helper = source.split("def enqueue_google_calendar_sync", 1)[1].split("def sync_class_to_google", 1)[0]
    assert "INSERT INTO google_calendar_sync_queue" in helper
    assert "UPDATE classes SET google_sync_status='pending'" in helper
    assert "session_group_id=(" in helper


def test_calendar_page_does_not_claim_saved_token_is_verified():
    template = (ROOT / "templates" / "google_calendar.html").read_text(encoding="utf-8")
    assert "La validez se confirma al realizar la sincronización" in template
    assert "solo las pone en cola" in template


def test_background_worker_uses_calendar_deduplication_for_retries():
    worker = (ROOT / "google_calendar_worker.py").read_text(encoding="utf-8")
    assert "sync_class_to_google(class_id, dedupe_calendar=True)" in worker


def test_coach_dashboard_shows_monthly_student_counts():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    template = (ROOT / "templates" / "dashboard.html").read_text(encoding="utf-8")
    assert "students_previous_month" in source and "students_current_month" in source
    assert "COUNT(DISTINCT student_id)" in source
    assert "status <> 'cancelled'" in source
    assert "Alumnos del mes pasado" in template
    assert "Alumnos del presente mes" in template


def test_coach_dashboard_lists_recovery_sessions_by_student():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    template = (ROOT / "templates" / "dashboard.html").read_text(encoding="utf-8")
    assert "recovery_rows" in source
    assert "cl.is_recovery=TRUE" in source
    assert "s.student_name" in source
    assert "Recuperaciones pendientes" in template
    assert "{{r.student_name" in template
    assert "{{display_date(r.date)}}" in template


def test_coach_bottom_navigation_no_longer_has_agenda_tab():
    template = (ROOT / "templates" / "layout.html").read_text(encoding="utf-8")
    coach_nav = template.split("{% elif session.get('role')=='coach'", 1)[1].split("{% endif %}", 1)[0]
    assert "new_class" not in coach_nav
    assert "Agenda" not in coach_nav
    assert "url_for('students')" in coach_nav


def test_v1228_batches_payment_package_counts_and_pending_pricing_reads():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "def refresh_period_pricing_for_students(c, students, month):" in source
    route = source.split('@app.route("/entrenador/pagos", methods=["GET","POST"])', 1)[1].split('@app.route("/entrenador/pago/<int:payment_id>/eliminar"', 1)[0]
    assert "COUNT(*) AS n FROM classes" in route
    assert "payment_id=ANY(%s)" in route
    assert "refresh_period_pricing_for_students(c, students, selected_month)" in route
    assert "for srow in students:" in route
    assert "c.execute(\"\"\"SELECT amount FROM classes WHERE student_id=%s" not in route


def test_v1228_batches_student_package_counts():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    detail = source.split('def student_detail(sid):', 1)[1].split('@app.route("/entrenador/clase/', 1)[0]
    assert "COUNT(*) FILTER (WHERE status IN ('attended','absent')) AS attended" in detail
    assert "payment_id=ANY(%s) GROUP BY payment_id" in detail
    assert 'c.execute("SELECT COUNT(*) AS n FROM classes WHERE payment_id=%s"' not in detail


def test_v1228_availability_recovery_suggestions_use_batched_class_read():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "def automatic_recovery_slots_for_students(c, students, today=None, horizon_days=45):" in source
    route = source.split('@app.route("/entrenador/disponibilidad", methods=["GET","POST"])', 1)[1].split('@app.route("/entrenador/disponibilidad/eliminar/', 1)[0]
    assert "automatic_recovery_slots_for_students(c,active_students,today,45)" in route
    assert "for st in c.execute(\"SELECT id,student_name,zone FROM students" not in route


def test_release_version_is_12_18_30():
    assert (ROOT / "VERSION.txt").read_text(encoding="utf-8").strip() == "12.18.30"


def test_v1229_parent_reprogramming_policy_matches_current_rules():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    template = (ROOT / "templates" / "reschedule.html").read_text(encoding="utf-8")
    assert "al menos <b>2 horas de anticipación</b>" in template
    assert "dentro del mismo mes" in template
    assert "Si no hay disponibilidad, la clase se pierde" in template
    assert "no puede volver a reprogramarse" in template
    assert "fuerza mayor, la clase será reprogramada" in template
    assert "mes siguiente" not in template
    assert "primera reprogramación pasa al mes siguiente" not in source
    assert "dentro del mismo mes" in source


def test_v1230_parent_preview_route_and_readonly_mode():
    source=(ROOT / "app.py").read_text(encoding="utf-8")
    template=(ROOT / "templates" / "parent.html").read_text(encoding="utf-8")
    detail=(ROOT / "templates" / "student_detail.html").read_text(encoding="utf-8")
    assert '/vista-padre' in source
    assert 'coach_preview' in source
    assert 'solo consulta' in template
    assert 'coach_parent_view' in detail

def test_v1230_students_active_count_is_explicit():
    source=(ROOT / "app.py").read_text(encoding="utf-8")
    template=(ROOT / "templates" / "students.html").read_text(encoding="utf-8")
    assert 'active_count=sum(1 for row in rows if row.get("status") == "active")' in source
    assert '{{active_count}} alumnos activos' in template

def test_v1230_availability_global_seed_handles_partial_turns():
    source=(ROOT / "app.py").read_text(encoding="utf-8")
    assert "g.month='global' AND g.turn=src.turn" in source
