"""Public Ticketing Portal routes (/portal) — enforces Dynamic Availability (Rule #1)."""

from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, BackgroundTasks, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.services.categorizer import categorize_purpose
from app.services.notifications import notification_service
from app.services.queue_engine import queue_engine
from app.services.realtime import notify_counters_changed, notify_queue_changed
from app.templating import templates
from app.validators import validate_application_payload

router = APIRouter()

ACTIVE_TICKET_COOKIE = "serbisyoq_active_ticket"


@router.get("/", include_in_schema=False)
def root_redirect() -> RedirectResponse:
    return RedirectResponse(url="/portal", status_code=302)


@router.get("/portal", response_class=HTMLResponse)
def portal_home(
    request: Request,
    tab: str = "apply",
    step: str = "welcome",
    ticket: str = "",
    q: str = "",
    error: str = "",
) -> HTMLResponse:
    # Core Business Rule #1: only categories that are active AND have >=1 ONLINE assigned counter
    categories = queue_engine.list_portal_available_categories()
    selectable = [c for c in categories if c["code"] != "O"]

    cookie_ticket = request.cookies.get(ACTIVE_TICKET_COOKIE, "")
    saved_details = queue_engine.get_ticket_details(cookie_ticket) if cookie_ticket else None

    active_details = None
    if ticket.strip():
        active_details = queue_engine.get_ticket_details(ticket.strip())
        if active_details:
            step = "ticket"
            tab = "apply"
        else:
            error = f"Ticket {ticket.strip().upper()} was not found for today."

    searched_details = None
    if tab == "search" and q.strip():
        searched_details = queue_engine.get_ticket_details(q.strip())
        if searched_details is None:
            error = f"Queue number '{q.strip().upper()}' was not found for today."

    return templates.TemplateResponse(
        request=request,
        name="portal/index.html",
        context={
            "active_tab": "search" if tab == "search" else "apply",
            "step": step if step in {"welcome", "form", "ticket"} else "welcome",
            "categories": categories,
            "selectable_purposes": selectable,
            "saved_details": saved_details,
            "active_details": active_details,
            "searched_details": searched_details,
            "search_query": q,
            "error": error,
            "form_values": {
                "applicant_name": "",
                "date_of_birth": "",
                "phone_number": "",
                "email": "",
                "address_line": "",
                "street": "",
                "barangay": "",
                "city": "",
                "province": "",
                "country": "Philippines",
                "purpose_choice": selectable[0]["code"] if selectable else "OTHERS",
                "other_purpose_text": "",
            },
        },
    )


@router.post("/portal/review", response_class=HTMLResponse)
def portal_review_submission(
    request: Request,
    applicant_name: str = Form(""),
    date_of_birth: str = Form(""),
    phone_number: str = Form(""),
    email: str = Form(""),
    address_line: str = Form(""),
    street: str = Form(""),
    barangay: str = Form(""),
    city: str = Form(""),
    province: str = Form(""),
    country: str = Form("Philippines"),
    purpose_choice: str = Form(""),
    other_purpose_text: str = Form(""),
) -> HTMLResponse:
    categories = queue_engine.list_portal_available_categories()
    selectable = [c for c in categories if c["code"] != "O"]
    available_codes = {c["code"] for c in categories}

    raw_form = {
        "applicant_name": applicant_name.strip(),
        "date_of_birth": date_of_birth.strip(),
        "phone_number": phone_number.strip(),
        "email": email.strip().lower(),
        "address_line": address_line.strip(),
        "street": street.strip(),
        "barangay": barangay.strip(),
        "city": city.strip(),
        "province": province.strip(),
        "country": country.strip() or "Philippines",
        "purpose_choice": purpose_choice.strip().upper(),
        "other_purpose_text": other_purpose_text.strip(),
    }

    error = ""
    validated = None
    if not categories:
        error = "All PESO service counters are currently offline. Please wait for staff to open a counter."
    else:
        validated, error = validate_application_payload(raw_form)
        if not error and validated is not None:
            if validated.purpose_choice != "OTHERS" and validated.purpose_choice not in available_codes:
                error = "Selected PESO service is currently unavailable."

    form_values = validated.model_dump() if validated is not None else raw_form

    if error:
        return templates.TemplateResponse(
            request=request,
            name="portal/index.html",
            status_code=400,
            context={
                "active_tab": "apply",
                "step": "form",
                "categories": categories,
                "selectable_purposes": selectable,
                "saved_details": None,
                "active_details": None,
                "searched_details": None,
                "search_query": "",
                "error": error,
                "form_values": form_values,
            },
        )

    if form_values["purpose_choice"] == "OTHERS":
        resolved_code = categorize_purpose(form_values["other_purpose_text"], available_codes)
    else:
        resolved_code = form_values["purpose_choice"]

    resolved_category = next(
        (c for c in categories if c["code"] == resolved_code),
        categories[0] if categories else None,
    )

    return templates.TemplateResponse(
        request=request,
        name="portal/confirm.html",
        context={
            "form_values": form_values,
            "resolved_category": resolved_category,
            "is_others": form_values["purpose_choice"] == "OTHERS",
        },
    )


@router.post("/portal/confirm")
def portal_confirm_generate(
    background_tasks: BackgroundTasks,
    category_code: str = Form(...),
    applicant_name: str = Form(...),
    date_of_birth: str = Form(""),
    phone_number: str = Form(...),
    email: str = Form(...),
    address_line: str = Form(...),
    street: str = Form(...),
    barangay: str = Form(...),
    city: str = Form(...),
    province: str = Form(""),
    country: str = Form("Philippines"),
    purpose_notes: str = Form(""),
) -> RedirectResponse:
    try:
        ticket, category = queue_engine.create_ticket(
            category_code=category_code,
            applicant_name=applicant_name,
            date_of_birth=date_of_birth,
            phone_number=phone_number,
            email=email,
            address_line=address_line,
            street=street,
            barangay=barangay,
            city=city,
            province=province,
            country=country,
            purpose_notes=purpose_notes,
        )
    except ValueError as exc:
        qs = urlencode({"step": "form", "error": str(exc)})
        return RedirectResponse(url=f"/portal?{qs}", status_code=303)

    background_tasks.add_task(notification_service.notify_ticket_created, ticket, category)
    notify_queue_changed()
    notify_counters_changed()

    response = RedirectResponse(
        url=f"/portal?ticket={ticket['queue_number']}", status_code=303
    )
    response.set_cookie(
        ACTIVE_TICKET_COOKIE,
        ticket["queue_number"],
        max_age=18 * 60 * 60,
        httponly=True,
        samesite="lax",
    )
    return response


@router.post("/portal/cancel-ticket")
def portal_cancel_ticket(queue_number: str = Form(...)) -> RedirectResponse:
    details = queue_engine.get_ticket_details(queue_number)
    if details and details["ticket"]["status"] == "WAITING":
        queue_engine.update_status(
            queue_number,
            "CANCELLED",
            cancel_reason="Cancelled by applicant on portal",
            record_undo=False,
        )
        notify_queue_changed()
        notify_counters_changed()

    response = RedirectResponse(url="/portal", status_code=303)
    response.delete_cookie(ACTIVE_TICKET_COOKIE)
    return response


@router.get("/portal/clear")
def portal_clear_saved_ticket() -> RedirectResponse:
    response = RedirectResponse(url="/portal", status_code=303)
    response.delete_cookie(ACTIVE_TICKET_COOKIE)
    return response
